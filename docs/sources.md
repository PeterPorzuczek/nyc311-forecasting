# Źródła zweryfikowane podczas implementacji

Weryfikacja 2026-11-22. Lokalny kod i archiwum są podstawowym wzorcem.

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
- [statsmodels 0.14.4 SARIMAX](https://www.statsmodels.org/v0.14.4/generated/statsmodels.tsa.statespace.sarimax.SARIMAX.html):
  simple_differencing=False. Wykonano test d=1 poziomów, get_forecast,
  low_memory=False, zbieżności i zgodności długości resid.
- [XGBoost parametry](https://xgboost.readthedocs.io/en/release_2.1.0/parameter.html):
  count:poisson oraz reg:squarederror. Strona wersjonowana przekierowuje do nowszej
  dokumentacji; zachowanie 2.1.3 sprawdzono bezpośrednio testami zainstalowanej
  biblioteki, w tym predict kontra exp(output_margin), jawny intercept i serializacja.
- [Jenkins Declarative Pipeline](https://www.jenkins.io/doc/book/pipeline/syntax/),
  [Credentials Binding](https://www.jenkins.io/doc/pipeline/steps/credentials-binding/):
  zwykły agent, options, post i opcjonalne bindingi; bez weryfikacji w kontrolerze.
- [Mongo Ubuntu](https://www.mongodb.com/docs/v8.0/tutorial/install-mongodb-on-ubuntu/),
  [Jenkins Linux](https://www.jenkins.io/doc/book/installing/linux/),
  [Jenkins Java support](https://www.jenkins.io/doc/administration/requirements/java/):
  podstawa instrukcji administracyjnej hosta, oddzielonej od codziennych buildów.
