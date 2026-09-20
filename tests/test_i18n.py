from artist_photo_manager.i18n import MESSAGES, normalize_locale, translate


def test_catalogs_have_identical_keys():
    assert set(MESSAGES["en"]) == set(MESSAGES["pt-BR"])


def test_locale_normalization_and_formatting():
    assert normalize_locale("pt_BR") == "pt-BR"
    assert normalize_locale("en-US") == "en"
    assert translate("pt-BR", "download.complete").startswith("Processamento")
    assert translate("en", "action.download_count", count=3) == "Download 3 image(s)"

