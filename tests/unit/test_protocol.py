import pytest

from assay.protocol import CommitmentError, HunterRef, format_commitment, parse_commitment, round_of_block

SHA = "3f2a9c1e" * 5


def test_roundtrip():
    text = format_commitment(7, "alice", "price-hunter", SHA)
    assert text == f"as1:7:alice/price-hunter@{SHA}"
    ref = parse_commitment(text)
    assert ref == HunterRef(7, "alice", "price-hunter", SHA)
    assert ref.clone_url == "https://github.com/alice/price-hunter.git"
    assert ref.encode() == text


def test_uppercase_sha_is_normalized():
    assert format_commitment(1, "a", "b", SHA.upper()).endswith(SHA)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "ms1:1:a/b@" + SHA,  # wrong prefix
        "as1:x:a/b@" + SHA,  # round not a number
        "as1:1:a/b@abc123",  # short sha
        "as1:1:a@" + SHA,  # missing repo
        "as1:1:-a/b@" + SHA,  # owner cannot start with '-'
        "as1:1:a/../b@" + SHA,  # path traversal
        "as1:1:a/..@" + SHA,
        "as1:1:a/b.git@" + SHA,
        "as1:1:a/b@" + SHA + ";rm -rf /",
        "as1:1:a/b@" + SHA + "\nextra",
    ],
)
def test_rejects_bad_commitments(bad):
    with pytest.raises(CommitmentError):
        parse_commitment(bad)


def test_rejects_oversize():
    with pytest.raises(CommitmentError):
        parse_commitment("as1:1:a/" + "b" * 600 + "@" + SHA)


def test_round_of_block():
    assert round_of_block(0, 360) == 0
    assert round_of_block(359, 360) == 0
    assert round_of_block(360, 360) == 1


def test_exam_seed_is_public_and_round_specific():
    from assay.protocol import exam_seed, round_start_block

    h = "0x9ea7d375bce2287fe7a2a5542f2b73b74a8d2324d3f29ccf64cbdbb624538a83"
    assert exam_seed(743, 24176, h) == exam_seed(743, 24176, h.upper().replace("0X", "0x"))  # anyone recomputes it
    assert exam_seed(743, 24176, h) != exam_seed(743, 24177, h)
    assert exam_seed(743, 24176, h) != exam_seed(744, 24176, h)
    assert exam_seed(743, 24176, h) != exam_seed(743, 24176, h[:-1] + "4")
    assert round_start_block(24176, 360) == 24176 * 360
    assert round_of_block(round_start_block(24176, 360), 360) == 24176
