"""Camera recognition: designed for a later phase, stubbed now (spec section 3)."""


class VisionStub:
    """Same interface a real model would have.  Always returns 'no opinion'."""

    def identify(self, slot_id: int, t: float):
        return None   # no opinion: (product_id, confidence) when implemented
