import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds as tr_bounds
from rasterio.warp import transform
from rasterio.windows import from_bounds

src = rasterio.open("data/arkusz.tif")

# srodek: Rynek w Opolu (EPSG:2180), przeliczony na uklad arkusza
xs, ys = transform("EPSG:2180", src.crs, [423772], [311890])
x, y = xs[0], ys[0]

# jak kwadrat wychodzi poza arkusz (Rynek jest blisko dolnej krawedzi), to przesuwam go do srodka
lewo, dol, prawo, gora = src.bounds
x = min(max(x, lewo + 400), prawo - 400)
y = min(max(y, dol + 400), gora - 400)

b =(x - 400, y - 400, x + 400, y + 400)  # kwadrat 800 x 800 m

okno = from_bounds(*b, src.transform)
obraz = src.read([1, 2, 3], window=okno, out_shape=(3, 8000, 8000),
                 resampling=Resampling.average, boundless=True)

with rasterio.open("data/centrum_10cm.tif", "w", driver="GTiff", width=8000, height=8000,
                   count=3, dtype=obraz.dtype, crs=src.crs,
                   transform=tr_bounds(*b, 8000, 8000), compress="deflate") as dst:
    dst.write(obraz)
print("gotowe")
