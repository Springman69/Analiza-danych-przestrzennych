# Zadanie 3: Simple Cars Detector

Aplikacja w Streamlit, która wczytuje ortofotomapę (GeoTIFF), wykrywa na niej samochody modelem YOLO i zaznacza je na mapie. Kod jest w `app.py`.

## Uruchomienie

```
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Dane

Ppobrałem z Geoportalu („Pobierz dane” → „Ortofotomapa wg rozdzielczości”) arkusz M-33-48-D-d-3-4 z 2024 r. (piksel 5 cm, ok. 1 GB). Skryptem `wytnij.py` wyciąłem z niego kwadrat 800 x 800 m przy Rynku w Opolu i zmniejszyłem go do 10 cm/piksel.

```
python wytnij.py
```

## Etap 1. Strona w Streamlit

![](screeny/1_start.png)

## Etap 2. Wczytanie GeoTIFF

Po wgraniu pliku w panelu bocznym są metadane: 8000 x 8000 px, 3 pasma (uint8), EPSG:2180, piksel 0,10 x 0,10. Obraz można przybliżać kółkiem myszy.

![](screeny/2_wczytany_plik.png)


## Etap 3. Model YOLO

Model `yolo11n-obb` jest trenowany na zdjęciach lotniczych (zbiór DOTA) i zwraca obrócone ramki. Interesują mnie klasy `small vehicle` i `large vehicle`. Na całym obrazie naraz model znajduje mało aut, bo zmniejsza obraz ok. 8 razy i samochód robi się za mały.

## Etap 4. Wykrywanie na kafelkach

Obraz jest dzielony na kafelki 1024 x 1024 px z zakładką 128 px, czyli 81 kafelków. Model znalazł 1425 pojazdów, a przy progu 0,25 zostało 1310. W instrukcji wyszło ok. 1400 (u autora: 1423), więc wynik jest podobny.

![](screeny/3_wykrywanie.png)

Po przybliżeniu ramki leżą na samochodach, a po najechaniu kursorem widać klasę, pewność i kolor:

![](screeny/4_przyblizenie.png)

Tabela z pozycją każdego auta w pikselach i we współrzędnych EPSG:2180:

![](screeny/5_tabela.png)

## Filtr po kolorze

Dodałem prostą funkcję `kolor_auta`: bierze średni kolor ze środka ramki i przypisuje go do jednej z grup (biały, szary, czarny, czerwony, zielony, niebieski, żółty). Po odznaczeniu białych zostało 1070 aut, czyli białych było 240.

![](screeny/6_filtr_koloru.png)

## Podsumowanie

- Dzielenie na kafelki jest konieczne, bez tego model nie widzi małych aut.
- Wyniki trzeba trzymać w `st.session_state`, bo Streamlit przy każdym kliknięciu uruchamia skrypt od nowa.
- Kolor jest liczony bardzo prosto i czasem się myli, np. przez cień albo szybę.
