from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_brand_assets_exist_for_home_assistant_and_hacs():
    expected_png_assets = (
        ROOT / "icon.png",
        ROOT / "brand" / "icon.png",
        ROOT / "brand" / "logo.png",
        ROOT / "custom_components" / "mytnb" / "icon.png",
        ROOT / "custom_components" / "mytnb" / "brand" / "icon.png",
        ROOT / "custom_components" / "mytnb" / "brand" / "logo.png",
    )

    for asset in expected_png_assets:
        assert asset.is_file()
        assert asset.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    assert (ROOT / "custom_components" / "mytnb" / "brand" / "icon.svg").is_file()
