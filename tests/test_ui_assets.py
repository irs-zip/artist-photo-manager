from importlib.resources import files


def test_review_candidate_can_be_approved_without_manual_link():
    script = (
        files("artist_photo_manager").joinpath("static", "app.js").read_text(encoding="utf-8")
    )

    assert 'class="secondary candidate-resolve"' in script
    assert "candidateButton.dataset.url" in script
    assert 'class="primary manual-resolve"' in script
    assert "review.manual_summary" in script

