# Architektura NYC311

## Dane, czas i kompletność

Źródłem jest NYC311 od 2020. Tożsamość sprawy: tekstowy unique_key. Nie usuwamy
różnych zgłoszeń pod wspólnym adresem. Liczymy napływ według lokalnego created_date
w America/New_York. Zmiana statusu lub closed_date nie zmienia liczby zgłoszeń.
Korekta daty, dzielnicy albo kategorii zmienia kolejny snapshot/agregat.

Logiczny run zamraża origin i target=origin+1. Snapshot zamraża rzeczywisty as_of
po wszystkich odczytach wejścia. Historyczne dane pobrane teraz nie otrzymują
fikcyjnej dawnej daty obserwacji. Walidacja retrospective_reconstructed przyjmuje
jawny lag publikacji; nie odtwarza dokładnie historycznej wiedzy dostawcy.

API jest pobierane w pełnych, półotwartych lokalnych dniach. Keyset to
(created_date, unique_key), a dla zmian (:updated_at, unique_key). Nie ma pomijania
rekordów na końcu dnia ani uznawania limitu strony za kompletność. Powtórzony kursor,
niezgodny filtr, obiekt błędu i niewłaściwy typ klucza kończą etap błędem.
429/5xx/transport mają ograniczone retry z backoff i obsługą Retry-After.

Pełny odczyt certyfikuje kompletność lokalnego pobrania. Domyślna dojrzałość:
wiek co najmniej dwa dni, dwa pełne odczyty oddalone 12 godzinami. Pierwszy lokalny
profil sześciu miesięcy jawnie dopuszcza jeden pełny odczyt dnia starszego o dwa dni.
To nie gwarantuje ostateczności źródła. Dojrzały pusty dzień daje zero;
niekompletny lub niepobrany pozostaje brakiem. Dziura wewnątrz historii blokuje
transformację. Dopuszczone opóźnienie danych maksymalnie siedem dni.

Daily obejmuje nowe dni, overlap, strumień zmian, najdawniej uzgadniane starsze
dni oraz ograniczoną porcję otwartych spraw. Brak rekordu w odpowiedzi nie oznacza
jego usunięcia. Budżet stron daje partial i wymaga resume tego samego runu.

## Mongo standalone: journal i blokada

Wspólny lease ingestion obejmuje backfill, daily i snapshot. Ma owner, expiry,
heartbeat i fence. W=1,j=true; nie wymagamy transakcji wielodokumentowych.

1. Niezmienny payload operacji trafia do journal jako prepared.
2. CAS właściciela/fence dołącza jedną operację pending i zwiększa sequence.
3. Zmienione wersje trafiają do raw_history przed raw_current.
4. Pełne zastąpienie raw_current ma filtr starszego write_sequence.
5. Journal otrzymuje applied; właściciel zwalnia pending przez CAS.
6. Checkpoint strony przesuwa się dopiero po zapisie całej strony. Pokrycie
   dnia jest kompletne dopiero po zakończeniu wszystkich stron.

Nowy właściciel kończy pending poprzednika przed nową operacją. Replay nie cofa
nowszej sekwencji ani nie tworzy nowego observed_at. Świeży HTTP to nowa obserwacja.
Paczki do 250 rekordów i 12 MB BSON mają jeden journal oraz osobne operation_id
batch_id:index. Powtórzony klucz w paczce jest obsługiwany kolejno, zachowując A→B→A.
Kolizję upsert przy replay uznajemy za bezpieczną dopiero po sprawdzeniu sekwencji;
pozostałe błędy i writeConcernErrors propagujemy. Brakujące pola są usuwane przez
pełne zastąpienie dokumentu; pola techniczne :* nie zmieniają hasha biznesowego.

Snapshot kopiuje ograniczone okno referencji unique_key+revision i pochodnych,
nie wczytuje całej surowej bazy do DataFrame. Niedokończona kopia ma oddzielną
generację i nie jest publikowana. Agregacja Mongo sprawdza zachowanie liczności.
Pochodne mają dataset_id i nie nadpisują poprzedniego snapshotu. Agregaty oraz
cechy zapisujemy w ograniczonych paczkach przez ten sam sprawdzony journal.

## Jeden wspólny model

Kandydaci: seasonal_naive, weekday_mean4, catboost_poisson. Dwa pierwsze to proste
reguły tygodniowe. CatBoost jest jednym modelem dla wszystkich grup, z Poisson,
CPU, ustalonym seed i naturalnymi kategoriami borough/complaint_type_group.
Nie ma osobnych dopasowań modeli do każdej serii ani modelu korekty błędów.

Cechy numeryczne wykorzystują tylko dane do cutoff. Okna 7/28 dni kończą się na
cutoff; opóźnienia 7/14/21/28 odnoszą się do target. Dostępność okien jest jawna.
Kalendarz target i znane święta nie wymagają przyszłych pomiarów. Brakujące cechy
pozostają NaN, a etykiety nie są imputowane. Wiersze treningowe mają min. 28 dni
wcześniejszej historii w profilu produkcyjnym. Kategorie nie są ręcznie kodowane
one-hot. has_time=True zachowuje chronologiczny porządek danych uczących.

Train/validation/predict używają tego samego FeatureEngineer. Walidacja dzieli
całe daty: trzy części po 14 dni, później holdout 28 dni. Dla target T dostępne
są etykiety do T−3 przy maturity_days=2. Model jest refitowany co siedem dni;
pomiędzy refitami cechy korzystają z nowszych dostępnych obserwacji. Nie wykorzystuje
się holdoutu do early stopping, strojenia ani wyboru zwycięzcy.

Wybór minimalizuje MAE publikowanych wyników, z deterministycznym rozstrzyganiem
remisów i wymaganiem 2% przewagi CatBoost nad najlepszym baseline'em. Błąd kandydata
jest raportowany, nie ukrywany. Za krótka historia prowadzi do jawnego baseline'u;
brak poprawnego baseline'u blokuje publikację. Holdout wybranego modelu oraz
baseline'u jest raportowany po zamrożeniu wyboru. Dane nie są automatycznie
przycinane po zmianie trendu; diagnostyka opisuje poziom, zera i zmianę średniej.

## Wynik całkowity i publikacja

Poisson.predict z prediction_type=Exponent zwraca expected_count w skali średniej;
nie eksponentujemy go ponownie. Funkcja integer_counts sprawdza nieujemność,
skończoność i zakres, potem stosuje floor(mean+0.5). Ten sam kontrakt obowiązuje
baseline'y, walidację, holdout oraz publikację. y_pred w Mongo jest liczbą całkowitą.
expected_count pozostaje oddzielnym polem technicznym. CSV i interfejs udostępniają
całkowite prognozy; suma miasta to suma tych wierszy. Błędy MAE/WAPE mogą być ułamkowe.

Model ma hash artefaktu, wersje bibliotek, cech, konfiguracji i kodu wykonania.
Rzeczywista prognoza musi przejść roundtrip pliku modelu przed publikacją.
Wyniki są rozdzielone na modele, metadane przebiegu i 36 dokumentów forecastów.
Completed pojawia się po komplecie zapisów oraz kontroli zegara aplikacji i Mongo
przed lokalną północą target. Czytelnik pokazuje wyłącznie completed.

Evaluate dopisuje wersjonowane oceny dopiero po uzyskaniu dojrzałych etykiet;
nie zmienia oryginalnej prognozy. Powtórzenie zapisu nie mnoży wyników.

## Wznowienie i trwałość

Po błędzie HTTP/Mongo wznowienie używa tego samego run_id, config i parametrów.
Najpierw odtwarza journal, potem checkpoint. Ukończonego snapshotu nie pobiera
ponownie. Po częściowym transform/prediction wznawia etap z tym samym input manifest.
Kody wyjścia: 0 sukces/no-op, 2 konfiguracja, 3 źródło/Mongo/lease,
4 jakość/partial, 5 modelowanie/publikacja. Kolejny etap wymaga completed wejścia.

Mongo, modele i raporty są poza workspace. Sekrety są w env/credentials;
nie w argumentach, config_hash ani logach. Testy używają własnych baz nyc311_test_*.
Restart test uruchamia własny natywny mongod, nie zatrzymuje usługi użytkownika.
