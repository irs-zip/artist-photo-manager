from importlib.resources import files


def test_review_candidate_can_be_approved_without_manual_link():
    script = (
        files("artist_photo_manager").joinpath("static", "app.js").read_text(encoding="utf-8")
    )

    assert 'class="secondary candidate-resolve"' in script
    assert "candidateButton.dataset.url" in script
    assert "/api/candidates/preview" in script
    assert "candidate-photo" in script
    assert 'class="primary manual-resolve"' in script
    assert "review.manual_summary" in script
    assert 'class="secondary upload-open"' in script
    assert "/api/uploads" in script
    assert "state.uploads" in script

    template = (
        files("artist_photo_manager").joinpath("templates", "index.html").read_text(
            encoding="utf-8"
        )
    )
    assert 'id="photo-upload-dialog"' in template
    assert 'accept="image/jpeg,.jpg,.jpeg"' in template


def test_configuration_ui_contains_directory_browser():
    package = files("artist_photo_manager")
    script = package.joinpath("static", "configuration.js").read_text(encoding="utf-8")
    template = package.joinpath("templates", "_directory_browser.html").read_text(
        encoding="utf-8"
    )

    assert "/api/setup/directory-browse" in script
    assert "select-directory" in script
    assert 'id="directory-browser"' in template
