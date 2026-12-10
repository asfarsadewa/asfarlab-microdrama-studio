"""The edit's loudness step must land on target: one-pass loudnorm missed by 1.4 LU on ep001."""
from studio import media


def test_two_pass_hits_target(tmp_path):
    src, out = tmp_path / "quiet.wav", tmp_path / "out.wav"
    # speech-like: a quiet tone that pulses on and off, well under target
    media.ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=12", "-af",
                 "volume=0.05,volume='if(lt(mod(t,3),2),1,0.1)':eval=frame", str(src))
    media.normalise_loudness(src, out, lufs=-14, tp=-1.5)
    lufs, peak = media.loudness(out)
    assert abs(lufs - -14) <= 0.5
    assert peak <= -1.0
