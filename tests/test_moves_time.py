"""How long moves.home() waits for the printer (B109)."""
import pytest

from vector3 import moves


# Measured on one printer, all the way and beeps included: the bed took 25.7 s at most.
@pytest.mark.parametrize("axes, took", [("Z", 25.7), ("X Y", 12)])
def test_longer_than_it_ever_took_and_far_shorter_than_before(axes, took):
    assert took + 10 < moves.homing_seconds(axes) < 45
