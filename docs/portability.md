# Przenośne uruchamianie — 23 listopada 2026

Skrypty przygotowania środowiska i lokalnego przebiegu są teraz w Pythonie:
`scripts/bootstrap.py` oraz `scripts/run_local.py`. Ten sam kod obsługuje ścieżki
środowiska wirtualnego POSIX i Windows. W repozytorium nie ma skryptów PowerShell.
Instrukcje w README pokazują polecenia POSIX i opisują uruchomienie przez Python na Windows.

Usunięto komentarze i docstringi ze źródeł, także testów. Porównanie drzew AST
z poprzednim commitem po pominięciu docstringów potwierdziło brak zmian obliczeń
i reguł pipeline’u. Opis CLI zachowano jako zwykły napis zamiast `__doc__`.
Wyjątki lintera dotyczące importów w entrypointach
przeniesiono do `pyproject.toml`.

Pełny zestaw z lokalnym MongoDB przeszedł: **72 testy**, bez pominięć, 141,65 s.
Pierwsze uruchomienie miało zbyt długą nazwę testowej bazy; poprawiono parametr
uruchomienia i powtórzono testy. Ruff przeszedł. Aplikacyjnej bazy nie czyszczono.

Nie strojono ponownie modeli ani nie zmieniano decyzji selekcji. Historyczne
protokoły eksperymentu zachowują oryginalne hashe plików. Usunięcie komentarzy
zmienia bajty źródeł; odtwarzanie tamtego eksperymentu wymaga jego historycznej
wersji kodu, a nie nadpisania zapisanych checksum.

Przenośne wdrożenie i testy ops znajdują się w osobnym
[repozytorium operacyjnym](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
