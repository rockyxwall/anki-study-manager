"""Unit tests for Anki Image Occlusion box formatting."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auto_io_pipeline import box_to_anki_rect, boxes_to_occlusion_field


def test_valid_box():
    rect = box_to_anki_rect({"ymin": 100, "xmin": 200, "ymax": 300, "xmax": 700}, pad=0)
    assert rect == "{{c1::image-occlusion:rect:left=0.2000:top=0.1000:width=0.5000:height=0.2000:oi=1}}"


def test_clamping_and_padding():
    rect = box_to_anki_rect({"ymin": 2, "xmin": 0, "ymax": 999, "xmax": 1000}, pad=10)
    assert rect is not None
    assert re.match(r"^\{\{c1::image-occlusion:rect:left=0\.0000:top=0\.0000:width=1\.0000:height=1\.0000:oi=1\}\}$", rect)


def test_degenerate_box_rejected():
    assert box_to_anki_rect({"ymin": 100, "xmin": 200, "ymax": 105, "xmax": 205}, pad=0) is None
    assert box_to_anki_rect({"ymin": 500, "xmin": 500, "ymax": 400, "xmax": 600}, pad=0) is None


def test_multiple_boxes():
    field = boxes_to_occlusion_field([
        {"ymin": 100, "xmin": 100, "ymax": 200, "xmax": 400},
        {"ymin": 300, "xmin": 100, "ymax": 450, "xmax": 500},
    ])
    assert field.count("{{c1::image-occlusion:rect:") == 2
    assert field.endswith("<br>")


if __name__ == "__main__":
    test_valid_box()
    test_clamping_and_padding()
    test_degenerate_box_rejected()
    test_multiple_boxes()
    print("All auto_io unit tests passed.")
