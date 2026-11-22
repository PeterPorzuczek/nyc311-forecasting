# Dane, czas, idempotencja i odzyskiwanie

## Kontrakt czasu

`created_date` to lokalny floating timestamp America/New_York. Agregujemy po dacie,
więc oba wystąpienia godziny przy zmianie DST należą do tego samego dnia. Nie
deduplikujemy dat, godzin ani adresów. UTC jest używane dla czasów technicznych.
`unique_key` jest tekstem i kluczem sprawy; ZIP źródła jest zachowany jako tekst
tak, jak zwraca go Socrata. Target liczy sprawy, nie incydenty i nie zamknięcia.

Inicjalizacja zapisuje `run_id`, `attempt_id`, `forecast_origin_date` oraz
`target_date=origin+1`. Dla D=2026-11-22 i C=2026-11-20 wynikiem jest
2026-11-23: business_horizon=1, effective_horizon=3, staleness=2.
Ingestion kończy wszystkie wymagane odczyty, następnie przy tej samej blokadzie
kopiuje wersje wejścia i pokrycie. Dopiero po kopii zapisuje `as_of_at` i wskazanie
ukończonego snapshotu w kontekście. Retry używa tych samych dat. Spóźniona
publikacja lub cutoff po początku target_date daje kod 5. Tryb `--purpose backtest`
musi być jawny; nie istnieje niejawny nowcast ani automatyczne przełączenie trybu.
Końcowy zapis completed ma dodatkowy atomowy warunek `$$NOW < publication_deadline`
po stronie Mongo, zamykający wyścig między kontrolą czasu w Pythonie a publikacją.

Snapshot zawiera klucze, revision, hash, pochodne i czasy obserwacji. Pełną wersję
źródła odtwarza się z `raw_history(unique_key, revision)`. Późniejsze zmiany
raw_current nie wpływają na dataset. Nieukończone generacje kopii nie mają
opublikowanego wskaźnika i nigdy nie są czytane przez model. Zachowujemy je do
jawnego administracyjnego audytu; rutynowy job niczego nie usuwa.

Walidacja modeli jest opisana jako **retrospective_reconstructed**: bieżący
snapshot historycznych spraw z założonym opóźnieniem. Nie twierdzimy, że dane
pobrane dziś były znane dawniej. System zachowuje zaobserwowane snapshoty, ale
pierwsza wersja nie implementuje dowolnego historycznego `--as-of` ani walidatora
point-in-time wybierającego osobny snapshot dla każdego dawnego originu.

## Import i dojrzałość

SoQL używa requests params i półotwartych przedziałów
`created_date >= 'D T00:00:00' AND created_date < 'D+1 T00:00:00'` — w kodzie
rzeczywiste ISO bez spacji przed T. Górna granica jest zamrożona dla runu.
Keyset ma parę `(created_date, unique_key)` albo `(:updated_at, unique_key)`;
drugi czas jest fixed UTC. Klucz porównujemy leksykograficznie, nie numerycznie.
Brak postępu, niesortowanie, obiekt błędu i niedotrzymanie filtra są awarią.
429/5xx/transport mają ograniczone retry, jitter i Retry-After; zbyt długie
Retry-After kończy próbę, umożliwiając późniejsze resume bez omijania limitu.

Aktualizacje są próbkowane przy inicjalizacji planu. Auto przechodzi na fallback
tylko przy potwierdzonym braku pola/struktury; timeout nie udaje braku wsparcia.
Pełne zastąpienie datasetu może zmienić wszystkie techniczne czasy. Hash pomija
pola `:*`, więc identyczna treść nie powoduje nowej wersji biznesowej.
Jeden run zachowuje stałe okno zmian, osobny cursor i watermark. Przy wyczerpaniu
budżetu zwraca partial/kod 4 i wymaga resume; watermark nie przeskakuje zaległości.

Daily: overlap od ostatniego zatwierdzonego zakresu, nadrobienie całej luki,
strumień aktualizacji, najdawniej sprawdzone starsze dni (także sprawy zamknięte),
porcje starszych otwartych spraw. Brak sprawy w odpowiedzi nie jest usunięciem.
Raport podaje zaległe dni i najstarsze sprawdzenie. Pierwszy update watermark
zaczyna się przy najstarszej lokalnej obserwacji z overlap; wcześniejsze rewizje
nieobserwowanych spraw mogą być wykryte tylko przez późniejsze reconciliation.

Domyślna dojrzałość: wiek >=2 dni i >=2 pełne odczyty oddalone o >=12 godzin.
To polityka lokalna, nie SLA NYC. Pierwszy backfill sam w sobie zwykle nie daje
dojrzałego datasetu: potrzebny drugi odczyt po odstępie. Puste dojrzałe dni dają
zero dla wszystkich skonfigurowanych grup. Dzień niedojrzały, niepobrany,
nieopublikowany według polityki lub niekompletny ma null. Dziura wewnętrzna
blokuje transformację, a końcowe braki wydłużają horyzont. Przy staleness>7
prognoza jest blokowana. Korekty prawdy nie niszczą wcześniejszych wersji.

## Standalone journal i lease

Wszystkie zapisy ingestion, coverage i checkpointów przechodzą przez ten sam
lease `ingestion`, niezależnie od Jenkins joba i CLI. Mongo ma w=1,j=true;
nie są używane transakcje wielodokumentowe.

Import zapisuje paczki do `write_batch_size=250` rekordów pod jedną autoryzacją
journal (maksymalnie 12 MB BSON). Każda pozycja ma własne operation_id
`batch_id:index`. Bulk write zachowuje historię przed stanem bieżącym oraz CAS
write_sequence. Replay częściowej paczki sprawdza każdą kolizję klucza; odrzuca
wszystkie błędy inne niż potwierdzony zapis tej samej lub nowszej sekwencji.
Powtórzony klucz w jednej paczce jest obsługiwany kolejno, aby zachować A→B→A.

1. Dokument operacji z pełnym docelowym payloadem trafia do `journal` (prepared).
2. Atomowy CAS w `pipeline_locks` sprawdza owner, fence i niewygasły lease;
   dołącza jeden `pending` operation_id oraz zwiększa sequence. To autoryzacja.
3. Jeśli zmieniła się treść, zapisywana jest niezmienna wersja raw_history
   pod operation_id, z unikalnym `(unique_key, revision)`.
4. Pełny dokument raw_current jest zastępowany pod warunkiem mniejszego
   write_sequence. Identyczny replay albo opóźniony stary zapis nie cofnie stanu.
5. Journal dostaje applied, następnie pending jest zwalniany przez CAS właściciela.
6. Checkpoint strony jest kolejną trwałą operacją, dopiero po wszystkich rekordach.
   Pokrycie dnia jest certyfikowane dopiero po zakończeniu wszystkich stron.

Nowy właściciel **najpierw kończy pending poprzednika**, a dopiero potem dopuszcza
nową operację. To usuwa okno między sprawdzeniem lease a opóźnionym zapisem:
możliwy opóźniony zapis dotyczy tego samego niezmiennego pending i przegrywa CAS
z późniejszym stanem. Sam fence dodany do dokumentu bez tej procedury nie wystarcza.
Heartbeat działa podczas HTTP i treningu; utrata lease blokuje dalsze zapisy.
Bezpieczne zwolnienie sprawdza owner i fence. Zegar hosta musi być poprawnie
synchronizowany; podstawowe wdrożenie używa jednego agenta i lokalnego Mongo.

Awaria przed autoryzacją pozostawia nieautoryzowany draft, którego się nie odtwarza.
Awaria po autoryzacji odtwarza uprzednio utrwalony payload i observed_at.
Ponowne HTTP to nowa obserwacja z nowym czasem. Przejście A→B→A ma trzy revision;
nie używamy unikalnego `(key, hash)` jako historii. Zapis starszej obserwacji
lub malejącej źródłowej wersji jest odrzucany, bez cofania raw_current.
Gdy źródło nie ma wiarygodnego czasu wersji, kolejność lokalnych obserwacji nie
jest dowodem, że poznaliśmy wszystkie zmiany między odczytami.

Po przerwaniu uruchom ten sam entrypoint z `--resume --run-id ID`, tą samą
konfiguracją i parametrami. Nie kasuj checkpointów i nie zmieniaj locków ręcznie.
Po wygaśnięciu lease następna próba odzyskuje operację. Konflikt indeksu unique
w istniejącej bazie wymaga audytu danych; aplikacja nie usuwa kolekcji ani duplikatów.
Liczniki insert/source_changed pochodzą z trwałej historii, nie modified_count.
`fetched` w raporcie liczy rekordy zatwierdzonych stron; awaria przed checkpointem
może oznaczać dodatkowy odczyt HTTP, nieudający dodatkowych spraw.

## Modele i artefakty

Panel: 5 boroughs × 5 jawnych kategorii + OTHER; domyślnie dodatkowy UNKNOWN.
UNKNOWN można wyłączyć z modelu; raw i licznik wyłączeń są zachowane. Słownik
jest wersjonowany. Snapshot przelicza grupowanie z oryginalnego complaint_type.
Status, closed_date i resolution_description nie są cechami napływu.

Lag_k oznacza dokładnie target-k. Nie zastępujemy go ostatnią dostępną wartością;
`last_available_count` ma osobną nazwę. Okna mają liczbę dostępnych dni i nie
wychodzą poza cutoff. Kalendarz jest znany z góry, kodowanie grup jest stałą
skonfigurowaną mapą. Nie ma skalerów ani uczenia preprocessingu przed foldami.
Domyślne okno treningowe ma maksymalnie 730 dni; nie jest to wynik testu stabilności.

Kandydaci: seasonal naive, średnia 4 wcześniejszych takich dni tygodnia, ARIMAX,
SARIMAX(tydzień), ARIMAX + XGBoost OOF, globalny XGBoost Poisson.
ARIMAX/SARIMAX mają osobne szeregi; krótkie/stałe/niezbieżne serie przechodzą na
seasonal naive i są nadal liczone w wyniku całej rodziny. Błąd całego kandydata
jest zapisany; nie usuwa jego trudnych grup z porównania. Korektor regresyjny
otrzymuje signed errors z wewnętrznych originów, bez targetów zewnętrznego foldu.

Wybór: 3×14 dni, późniejszy holdout 28 dni, min 90 dni w najwcześniejszym
treningu. Wszystkie serie danej daty mają ten sam podział. Opóźnienie dostępności
to maturity_days, a refit co 7 dni jest odtwarzany w walidacji. Każda sekwencja
selection/holdout rozpoczyna się refitem. Holdout nie wybiera zwycięzcy.
Brak wystarczającej historii daje jawny baseline; brak poprawnego baseline oznacza
błąd. MAE waży równo każdą wymaganą parę grupa-dzień, próg zysku nad baseline=2%,
remisy rozstrzyga jawna kolejność od prostszych modeli. WAPE przy zerze ma null.

Budżet każdego kandydata to osobny natywny proces z timeoutem, limitami CPU
i liczbą iteracji. Przekroczenie jest raportowane. ARIMA używa poziomów
simple_differencing=False i przechodzi wszystkie dni do targetu. Przy reuse
parametry ARIMA nie są refitowane, lecz stan jest warunkowany nowymi dojrzałymi
obserwacjami. Korekty starszej części treningu trafiają do następnego refitu.

train zawsze porównuje/trenuje; reuse wymaga jawnego lub ostatniego zgodnego
ukończonego modelu; auto trenuje gdy brak modelu, naruszona zgodność/hash albo
minął refit_days. Reuse zachowuje selection_run_id i pierwotną datę porównania.
Artefakty pickle są wyłącznie z własnego zaufanego trwałego katalogu, sprawdzane
przez SHA-256, wersje bibliotek, config_hash i schemat. Nie należy ładować cudzych
plików pickle. Serializacja jest sprawdzana na rzeczywistej prognozie przed publikacją.

Wyniki zapisują się osobno. Odbiorca odczytuje forecasts dopiero po statusie
completed w prediction_results. Nie ma nadpisywanego wskaźnika „ostatniego”:
zapytanie o ostatni ukończony production run pełni tę rolę. Błąd częściowego
runu nie zmienia poprzedniego ukończonego. Nowy run tworzy historię; retry
ukończonego runu jest no-op. Każda nowa wersja dojrzałej etykiety tworzy osobną
forecast_evaluation, bez zmiany oryginalnej prognozy. Przedziały pozostają null
z powodem; przedziały predykcji wymagają osobnej kalibracji.
