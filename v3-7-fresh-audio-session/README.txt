Acoustic Studio v3.7 — Fresh Audio Session
- Separate test build; v1–v3.6 remain unchanged.
- Based on the known earlier input-test lifecycle: acquire selected exact input, create a fresh AudioContext for each start, and close it on stop/failure.
- This specifically tests whether reusing a suspended AudioContext in v3.6 contributed to the iPadOS input-routing issue.
- Device ID metadata is not treated as proof of the physical audio signal source.
- Not yet hardware-verified on iPad + XTONE.
