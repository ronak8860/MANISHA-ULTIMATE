import pytest

from manisha.core.vision_research import build_research_urls, normalize_research_query


def test_research_query_is_trimmed_and_bounded():
    assert normalize_research_query("  stainless steel mixer  ") == "stainless steel mixer"
    with pytest.raises(ValueError):
        normalize_research_query("   ")
    with pytest.raises(ValueError):
        normalize_research_query("x" * 501)
    with pytest.raises(ValueError):
        normalize_research_query("camera\nsearch")


def test_research_urls_cover_web_images_videos_and_news():
    urls = build_research_urls("wireless barcode scanner")
    assert set(urls) == {"web", "images", "videos", "news"}
    assert urls["web"].startswith("https://www.google.com/search?q=")
    assert urls["images"].startswith("https://www.google.com/search?tbm=isch&q=")
    assert urls["videos"].startswith("https://www.youtube.com/results?search_query=")
    assert urls["news"].startswith("https://www.google.com/search?tbm=nws&q=")
    assert "wireless+barcode+scanner" in urls["web"]


def test_research_urls_reject_non_string_values():
    with pytest.raises(ValueError):
        build_research_urls(None)
