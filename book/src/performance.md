# Performance: where the frame goes

The game does all its work in the NMI handler, and a frame lags when that
work takes longer than a frame. This page is `docs/profile-stage2.md`,
the cycle profile of stage 2 (the stage that lags most), made with
`make profile` (`tools/profile.py`). The lag of every stage is in
`docs/lag-report.md`.

---

{{#include ../../docs/profile-stage2.md:2:}}
