from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from publicarx import posting


def test_x_length_basic_urls_emoji_and_cjk():
    assert posting.x_length("Hola, mundo") == 11
    assert posting.x_length("https://example.com/very/long/path?q=1") == 23
    assert posting.x_length("Mira https://example.com/a.") == len("Mira ") + 23 + 1
    assert posting.x_length("🎬 vídeo") == 2 + 1 + 5
    assert posting.x_length("漢字") == 4
    assert posting.x_length("https://a.test https://b.test") == 23 + 1 + 23
    assert posting.x_length("()https://example.com/a?x=1&y=2!") == 2 + 23 + 1
    assert posting.x_length("") == 0


def test_validate_template_allows_defaults_and_rejects_unknown_fields():
    valid = [
        posting.DEFAULT_TEMPLATES["rss"],
        posting.DEFAULT_TEMPLATES["youtube"],
        "{title} — {link} ({source})",
        "{{literal}} {title}",
        "{summary}\n{link}",
    ]
    for template in valid:
        assert posting.validate_template(template)
    invalid = [
        "",
        "   ",
        "Hola {nope}",
        "Hola {0}",
        "Hola {}",
        "Hola {title!r}",
        "Hola {title:>10}",
        "Hola {title",
        "Hola title}",
        "{title.__class__}",
    ]
    for template in invalid:
        with pytest.raises(posting.TemplateError):
            posting.validate_template(template)


def test_clean_text_strips_html_scripts_and_entities():
    raw = "<p>Hola <b>mundo</b></p><script>alert('x')</script> &amp; más"
    assert posting.clean_text(raw) == "Hola mundo & más"
    assert posting.clean_text("  línea\n  dos  ") == "línea dos"
    assert posting.clean_text(None) == ""
    assert posting.clean_text("x" * 20, max_len=10) == "xxxxxxxxx…"
    assert posting.clean_text("<style>p{color:red}</style>Texto<br>siguiente") == "Texto siguiente"


def test_render_template_escaped_braces():
    assert posting.render_template("{{hola}} {title}", {"title": "Noticia"}) == "{hola} Noticia"


def test_compose_short_returns_exact_text():
    text = posting.compose_post(
        "{title}\n\n{link}", {"title": "Noticia", "link": "https://example.com/a"}
    )
    assert text == "Noticia\n\nhttps://example.com/a"


def test_compose_long_title_truncates_and_keeps_link():
    title = "Una noticia muy larga " * 30
    link = "https://example.com/noticia/123?utm_source=x&utm_medium=y"
    text = posting.compose_post(posting.DEFAULT_TEMPLATES["rss"], {"title": title, "link": link})
    assert posting.x_length(text) <= 280
    assert text.endswith(link)
    assert "…" in text
    assert text.startswith("📰 Una noticia muy larga")
    assert len(text) < 320


def test_default_templates_include_summary_and_emojis():
    assert posting.DEFAULT_TEMPLATES == {
        "rss": "📰 {title}\n\n{summary}\n\n{link}",
        "youtube": "🎬 {title}\n\n{summary}\n\n{link}",
    }


def test_compose_with_summary_truncates_summary_when_needed():
    template = "{title}\n\n{summary}\n\n{link}"
    values = {
        "title": "Titular " * 20,
        "summary": "Resumen " * 100,
        "link": "https://example.com/x",
    }
    text = posting.compose_post(template, values)
    assert posting.x_length(text) <= 280
    assert "https://example.com/x" in text
    assert "…" in text
    assert "Titular" in text


def test_compose_counts_long_link_as_23():
    title = "a" * 250
    link = "https://example.com/" + "x" * 200
    text = posting.compose_post("{title} {link}", {"title": title, "link": link})
    assert posting.x_length(text) <= 280
    assert link in text  # el enlace nunca se recorta


def test_compose_with_huge_title_and_summary_uses_only_title_and_link():
    template = "{title}\n\n{summary}\n\n{link}"
    values = {
        "title": "Titular enorme " * 60,
        "summary": "Resumen larguísimo " * 100,
        "link": "https://example.com/noticia",
    }
    text = posting.compose_post(template, values)
    assert posting.x_length(text) <= 280
    title_part, link_part = text.split("\n\n")
    assert title_part.startswith("Titular enorme Titular") and title_part.endswith("…")
    assert "Resumen" not in text
    assert link_part == "https://example.com/noticia"
    assert text.count("…") == 1


def test_compose_with_long_title_and_long_summary_keeps_full_title():
    template = "{title}\n\n{summary}\n\n{link}"
    values = {
        "title": "Un titular que cabe entero",
        "summary": "Resumen " * 100,
        "link": "https://example.com/x",
    }
    text = posting.compose_post(template, values)
    assert posting.x_length(text) <= 280
    assert text.startswith("Un titular que cabe entero\n\nResumen")
    assert text.endswith("…\n\nhttps://example.com/x")


def test_compose_keeps_full_title_and_trims_summary_first():
    template = "{title}\n\n{summary}\n\n{link}"
    values = {"title": "T" * 250, "summary": "R" * 50, "link": "https://example.com/x"}
    text = posting.compose_post(template, values)
    assert posting.x_length(text) <= 280
    title_part, summary_part, link_part = text.split("\n\n")
    assert title_part == "T" * 250
    assert summary_part.startswith("R") and summary_part.endswith("…")
    assert len(summary_part) < 50
    assert link_part == "https://example.com/x"


def test_compose_drops_summary_when_title_alone_cannot_fit():
    template = "{title}\n\n{summary}\n\n{link}"
    values = {"title": "T" * 350, "summary": "Resumen corto", "link": "https://example.com/x"}
    text = posting.compose_post(template, values)
    assert posting.x_length(text) <= 280
    title_part, link_part = text.split("\n\n")
    assert title_part.startswith("T" * 100) and title_part.endswith("…")
    assert len(title_part) < 350
    assert "Resumen corto" not in text
    assert link_part == "https://example.com/x"


def test_compose_without_summary_collapses_leftover_blank_lines():
    template = "📰 {title}\n\n{summary}\n\n{link}"
    values = {"title": "T" * 252, "summary": "", "link": "https://example.com/x"}
    text = posting.compose_post(template, values)
    assert text == "📰 " + "T" * 252 + "\n\nhttps://example.com/x"


def test_compose_keeps_full_title_and_trims_summary_when_summary_is_huge():
    template = "{title}\n\n{summary}\n\n{link}"
    values = {"title": "Titular corto", "summary": "R" * 400, "link": "https://example.com/x"}
    text = posting.compose_post(template, values)
    assert posting.x_length(text) <= 280
    title_part, summary_part, link_part = text.split("\n\n")
    assert title_part == "Titular corto"
    assert summary_part.startswith("RRR") and summary_part.endswith("…")
    assert link_part == "https://example.com/x"


def test_compose_impossible_template_returns_shortest_version():
    template = "x" * 300 + " {title}"
    text = posting.compose_post(template, {"title": "Hola"})
    assert text == "x" * 300 + " "
    assert posting.x_length(text) > 280


def test_intent_url_encodes_text_roundtrip():
    text = "Hola ñandú 🎬\nhttps://example.com/a?x=1&y=2 #nota"
    url = posting.intent_url(text)
    parts = urlsplit(url)
    assert parts.scheme == "https"
    assert parts.netloc == "x.com"
    assert parts.path == "/intent/post"
    assert parse_qs(parts.query)["text"] == [text]
    assert " " not in url and "#" not in url.split("?", 1)[1]
