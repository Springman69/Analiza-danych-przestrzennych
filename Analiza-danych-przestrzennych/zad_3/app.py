"""Simple Cars Detector: upload a GeoTIFF, run vehicle detection tile by tile and draw the boxes."""

import base64
import io

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from PIL import Image
from rasterio.io import MemoryFile
from ultralytics import YOLO

MODEL_FILE = "yolo11n-obb.pt"  # trained on DOTA (aerial images), downloaded on first use
VEHICLE_CLASSES = {"small vehicle", "large vehicle"}

TILE = 1024  # the model sees the image in tiles of this size
OVERLAP = 128  # tiles overlap, so a car on a tile edge is whole in one of them
MIN_CONF = 0.1  # detection keeps weak boxes too; the slider filters them afterwards

DISPLAY_MAX_PX = 3000  # larger images are shrunk for display only (zooming in shows no more detail)
BOX_COLOR = "#ffe600"
PLOTLY_CONFIG = {"scrollZoom": True, "displaylogo": False}

KOLORY = ["biały", "szary", "czarny", "czerwony", "zielony", "niebieski", "żółty"]


@st.cache_data
def read_geotiff(data: bytes) -> tuple[np.ndarray, dict]:
    """GeoTIFF bytes -> RGB image (H, W, 3, uint8) + basic metadata."""
    with MemoryFile(data) as memfile, memfile.open() as src:
        bands = src.read(list(range(1, min(src.count, 3) + 1)))
        meta = {
            "width": src.width, "height": src.height, "count": src.count, "dtype": src.dtypes[0],
            "crs": src.crs.to_string() if src.crs else None, "res": src.res, "transform": src.transform,
        }
    if bands.shape[0] == 1:  # single band -> grayscale shown as RGB
        bands = np.repeat(bands, 3, axis=0)
    return to_uint8(bands).transpose(1, 2, 0), meta


def to_uint8(bands: np.ndarray) -> np.ndarray:
    """Stretch any data type to 0-255 (2-98 percentile), so e.g. 16-bit images are visible."""
    if bands.dtype == np.uint8:
        return bands
    low, high = np.nanpercentile(bands, (2, 98))
    return (np.clip((bands - low) / max(high - low, 1e-9), 0, 1) * 255).astype(np.uint8)


@st.cache_resource
def load_model() -> YOLO:
    return YOLO(MODEL_FILE)


@st.cache_data
def image_source(image: np.ndarray) -> tuple[str, float]:
    """Image as a JPEG data URI (shrunk to DISPLAY_MAX_PX) + how many original pixels one shown pixel covers."""
    picture = Image.fromarray(image)
    picture.thumbnail((DISPLAY_MAX_PX, DISPLAY_MAX_PX))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode(), image.shape[1] / picture.width


def tiles(width: int, height: int) -> list[tuple[int, int]]:
    """Top-left corners (col, row) of overlapping tiles covering the whole image."""
    step = TILE - OVERLAP
    return [(col, row) for row in range(0, max(height - OVERLAP, 1), step)
            for col in range(0, max(width - OVERLAP, 1), step)]


def detect_tile(image: np.ndarray, col: int, row: int) -> list[dict]:
    """Vehicles in one tile, with corners in pixels of the whole image."""
    tile = image[row:row + TILE, col:col + TILE]
    # The model expects BGR. agnostic_nms: one car must not come back as both "small" and "large vehicle".
    result = load_model().predict(tile[..., ::-1].copy(), imgsz=TILE, conf=MIN_CONF, agnostic_nms=True, verbose=False)[0]
    boxes = []
    for corners, cls, score in zip(result.obb.xyxyxyxy.cpu().numpy(), result.obb.cls.tolist(), result.obb.conf.tolist()):
        label = result.names[int(cls)]
        cx, cy = corners.mean(axis=0)
        # Overlapping tiles see the same car twice; keep it only in the tile whose inner part holds its centre.
        inner = (col == 0 or cx >= OVERLAP / 2) and (row == 0 or cy >= OVERLAP / 2) \
            and (col + TILE >= image.shape[1] or cx < TILE - OVERLAP / 2) \
            and (row + TILE >= image.shape[0] or cy < TILE - OVERLAP / 2)
        if label in VEHICLE_CLASSES and inner:
            boxes.append({"label": label, "score": score, "corners": corners + (col, row)})
    return boxes


def kolor_auta(image, box):
    # srednia z malego kwadratu 10x10 px na srodku ramki (to bedzie dach auta)
    x, y = box["corners"].mean(axis=0).astype(int)
    kawalek = image[max(y - 5, 0):y + 5, max(x - 5, 0):x + 5]
    r, g, b = kawalek.reshape(-1, 3).mean(axis=0)
    jasnosc = (r + g + b) / 3

    # jak kanaly sa podobne to auto jest bez koloru (bialy / szary / czarny)
    if max(r, g, b) - min(r, g, b) < 30:
        if jasnosc > 170:
            return "biały"
        if jasnosc < 60:
            return "czarny"
        return "szary"
    # w przeciwnym razie wygrywa najmocniejszy kanal
    if r > b and g > b and abs(r - g) < 40:
        return "żółty"
    if r >= g and r >= b:
        return "czerwony"
    if g >= r and g >= b:
        return "zielony"
    return "niebieski"


def interactive_view(image: np.ndarray, boxes: list[dict]) -> go.Figure:
    """Zoomable image (scroll wheel, drag to pan) with vehicle boxes; axes are pixels of the original image."""
    source, scale = image_source(image)
    # x0/y0: plotly places pixel centres at x0, x0 + dx, ...; box corners use pixel edges (0 = left edge).
    fig = go.Figure(go.Image(source=source, dx=scale, dy=scale, x0=scale / 2, y0=scale / 2, hoverinfo="skip"))
    xs, ys = [], []
    for box in boxes:  # all boxes in one trace, separated by None, so even thousands draw fast
        corners = box["corners"]
        xs += [*corners[:, 0], corners[0, 0], None]
        ys += [*corners[:, 1], corners[0, 1], None]
    # go.Scatter (SVG), not Scattergl: the WebGL layer gets a wrong size over an image with locked aspect ratio.
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line={"color": BOX_COLOR, "width": 2}, hoverinfo="skip"))
    centres = np.array([box["corners"].mean(axis=0) for box in boxes]).reshape(-1, 2)
    fig.add_trace(go.Scatter(  # invisible points in box centres, only for the hover label
        # plain lists: numpy arrays get a binary encoding that older plotly.js bundled in Streamlit may not read
        x=centres[:, 0].tolist(), y=centres[:, 1].tolist(), mode="markers", marker={"size": 10, "opacity": 0},
        customdata=[[box["label"], box["score"], box["kolor"]] for box in boxes],
        hovertemplate="%{customdata[0]}<br>pewność: %{customdata[1]:.2f}<br>kolor: %{customdata[2]}<extra></extra>",
    ))
    fig.update_layout(height=750, margin={"l": 0, "r": 0, "t": 0, "b": 0}, dragmode="pan", showlegend=False)
    fig.update_xaxes(visible=False, range=[0, image.shape[1]])
    fig.update_yaxes(visible=False, range=[image.shape[0], 0], scaleanchor="x")  # rows grow downwards
    return fig


def results_table(boxes: list[dict], transform) -> pd.DataFrame:
    """One row per vehicle: class, confidence, centre in pixels and in map coordinates."""
    rows = []
    for box in boxes:
        col, row = box["corners"].astype(float).mean(axis=0)  # float64: map coordinates need the precision
        x, y = transform * (col, row)  # pixel -> map coordinates of the box centre
        rows.append({"klasa": box["label"], "pewność": round(box["score"], 2), "kolor": box["kolor"],
                     "kolumna": round(col), "wiersz": round(row), "x": round(x, 2), "y": round(y, 2)})
    return pd.DataFrame(rows, columns=["klasa", "pewność", "kolor", "kolumna", "wiersz", "x", "y"])


st.set_page_config(page_title="Simple Cars Detector", page_icon="🚗", layout="wide")

st.title("🚗 Simple Cars Detector")
st.write("Wgraj zdjęcie lotnicze lub ortofotomapę w formacie GeoTIFF i kliknij „Wykrywaj”.")

uploaded = st.file_uploader("Plik GeoTIFF", type=["tif", "tiff"])
if uploaded is None:
    st.stop()

image, meta = read_geotiff(uploaded.getvalue())

with st.sidebar:
    st.header("Metadane")
    st.write(f"Rozmiar: {meta['width']} x {meta['height']} px, pasma: {meta['count']} ({meta['dtype']})")
    st.write(f"Układ współrzędnych: {meta['crs'] or 'brak (zwykły TIFF)'}")
    if meta["crs"]:
        st.write(f"Rozmiar piksela: {meta['res'][0]:.2f} x {meta['res'][1]:.2f}")
        # zadanie z etapu 2 - narozniki obrazu w ukladzie mapy
        x1, y1 = meta["transform"] * (0, 0)
        x2, y2 = meta["transform"] * (meta["width"], meta["height"])
        st.write(f"Lewy górny narożnik: x = {x1:.2f}, y = {y1:.2f}")
        st.write(f"Prawy dolny narożnik: x = {x2:.2f}, y = {y2:.2f}")

# Results live in session_state, so they survive reruns (e.g. moving the slider); a new file clears them.
if st.session_state.get("file_id") != uploaded.file_id:
    st.session_state.file_id = uploaded.file_id
    st.session_state.boxes = None

if st.button("Wykrywaj", type="primary"):
    positions = tiles(meta["width"], meta["height"])
    progress = st.progress(0.0, text="Wczytuję model...")
    boxes = []
    for i, (col, row) in enumerate(positions, start=1):
        boxes += detect_tile(image, col, row)
        progress.progress(i / len(positions), text=f"Kafelek {i} z {len(positions)}: wykryto {len(boxes)} pojazdów")
    for box in boxes:
        box["kolor"] = kolor_auta(image, box)
    st.session_state.boxes = boxes

boxes = st.session_state.boxes
if boxes is None:
    st.plotly_chart(interactive_view(image, []), config=PLOTLY_CONFIG, width="stretch")
    st.stop()

conf = st.slider("Próg pewności", MIN_CONF, 0.95, 0.25, 0.05)
wybrane_kolory = st.multiselect("Kolor pojazdu", KOLORY, default=KOLORY)
shown = [b for b in boxes if b["score"] >= conf and b["kolor"] in wybrane_kolory]

st.subheader(f"Wykryte pojazdy: {len(shown)}")
st.caption("Kółko myszy przybliża i oddala, przeciąganie przesuwa obraz, podwójne kliknięcie wraca do całości.")
st.plotly_chart(interactive_view(image, shown), config=PLOTLY_CONFIG, width="stretch")

st.dataframe(results_table(shown, meta["transform"]), hide_index=True)
