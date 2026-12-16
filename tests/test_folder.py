from custom_components.gentle_wake.folder import RANDOM, folder_id, media_item, pick_other

FOLDER = [("media-source://media_source/local/natur/bach.mp3", "bach"), ("media-source://media_source/local/natur/meer.mp3", "meer")]
BACH, MEER = FOLDER[0][0], FOLDER[1][0]


def test_folder_id():
    assert folder_id("local", "/wecker/natur/ ") == "media-source://media_source/local/wecker/natur"


def test_pick_other_never_repeats_if_it_can():
    assert pick_other([BACH, MEER], BACH, 0.0) == MEER
    assert pick_other([BACH, MEER], BACH, 0.99) == MEER
    assert pick_other([BACH], BACH, 0.5) == BACH  # only one: repeat rather than nothing
    assert pick_other([], None, 0.5) is None


def test_media_item_for_each_kind_of_stored_value():
    picked = {"media_content_id": "media-source://x", "media_content_type": "audio/mpeg"}
    assert media_item(picked, FOLDER, None, 0.0) == picked  # media selector value: as is
    assert media_item(MEER, FOLDER, None, 0.0) == {"media_content_id": MEER, "media_content_type": "music"}
    assert media_item(RANDOM, FOLDER, MEER, 0.0)["media_content_id"] == BACH
    assert media_item(RANDOM, [], None, 0.0) is None  # random from an empty folder
    assert media_item(None, FOLDER, None, 0.0) is None
