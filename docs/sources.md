# Źródła zweryfikowane podczas implementacji

Weryfikacja 2026-11-22. Dokumentacja API oraz testy przypiętych bibliotek.

- [NYC311 metadata/about](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9/about_data): zakres od 2020.
- Odczyt `https://data.cityofnewyork.us/api/views/erm2-nwe9.json`: nazwa datasetu
  „311 Service Requests from 2020 to Present”, unique_key=text,
  created_date=calendar_date.
- Mały rzeczywisty odczyt API: select unique_key,:updated_at; where
  `:updated_at >= '2026-01-01T00:00:00Z'`; order `:updated_at,unique_key`; limit 2.
  HTTP 200, dwa tekstowe klucze i ten sam fixed timestamp z milisekundami/Z.
  Osobna próba sortowania wybranego dnia po updated_at przekroczyła timeout;
  nie uznano jej za pusty dzień. Probe dostępności jest też częścią klienta runtime.
- [Socrata system fields](https://dev.socrata.com/docs/system-fields.html): jawny select,
  fixed timestamp i uwaga o pełnym zastąpieniu datasetu.
- [SoQL where](https://dev.socrata.com/docs/queries/where.html): warunki AND/OR keyset.
- [Floating timestamp](https://dev.socrata.com/docs/datatypes/floating_timestamp.html):
  czas bez offsetu, interpretowany w lokalnej strefie dostawcy.
- [Mongo atomicity](https://www.mongodb.com/docs/manual/core/write-operations-atomicity/):
  atomowość dokumentu i oczekiwana wartość w filtrze konkurencyjnego update.
- [Mongo unique indexes](https://www.mongodb.com/docs/manual/core/index-unique/):
  unikalność niezależna od przedzapisowego find.
- [PyMongo bulk writes](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/crud/bulk-write/):
  collecton bulk_write oraz propagowanie błędów; używane API sprawdzono również
  wykonaniem z zainstalowanym PyMongo 4.10.1 na Mongo 8.2.6.
- [CatBoost categorical features](https://catboost.ai/docs/en/features/categorical-features): kategorie bez ręcznego one-hot encodingu.
- [CatBoost Poisson](https://catboost.ai/docs/en/concepts/loss-functions-regression): nieujemne zliczenia.
- [CatBoost predict](https://catboost.ai/docs/en/concepts/python-reference_catboostregressor_predict): Exponent zwraca średnią, RawFormulaVal logarytm średniej; sprawdzono testem.
- [CatBoost has_time](https://catboost.ai/docs/en/references/training-parameters/common#has_time): zachowanie porządku obiektów podczas uczenia.
- [CatBoost 1.2.10](https://pypi.org/project/catboost/1.2.10/): przypięta i uruchomiona wersja Windows CPython 3.12.
- [Socrata LIMIT](https://dev.socrata.com/docs/queries/limit.html): domyślnie 1000 rekordów; jawny limit i pełna paginacja są konieczne.
- [Jenkins Declarative Pipeline](https://www.jenkins.io/doc/book/pipeline/syntax/),
  [Credentials Binding](https://www.jenkins.io/doc/pipeline/steps/credentials-binding/):
  zwykły agent, options, post i opcjonalne bindingi; bez weryfikacji w kontrolerze.
- [Mongo Ubuntu](https://www.mongodb.com/docs/v8.0/tutorial/install-mongodb-on-ubuntu/),
  [Jenkins Linux](https://www.jenkins.io/doc/book/installing/linux/),
  [Jenkins Java support](https://www.jenkins.io/doc/administration/requirements/java/):
  podstawa instrukcji administracyjnej hosta, oddzielonej od codziennych buildów.
