# Photo measurement with the printed board: physical accuracy test

Status: NOT RUN. Written 2026-10-14 (research runs manors-20261014-9b831d and manors-20261014-788749). Test device: iPhone 11 Pro (no LiDAR).

The automated tests use rendered images, so they prove the geometry and nothing more. Until this test is run on a real phone against a tape measure, the accuracy of photo measurement is unknown. Every photo size stays unverified until someone confirms it on the desktop, whatever this test shows.

## What is being tested
Hypothesis (research finding F13, not a promise): with the printed board's real size measured and entered, the board taped flat on a door, and the camera roughly square to it, the door's width comes out within about 2 percent of a tape measure at 1.5 m.

## You need
- The board: on the desktop Measure page, "download the measuring board", or the PDF prepared for the test. Print at Actual size (100 percent), never "Fit to page"; turn off the printer's Borderless option.
- A rigid ruler (better than a tape measure for the board) and a tape measure (for the door).
- One interior door (closed), and tape.
- The iPhone 11 Pro.

## Steps
1. **Measure the printed board.** With the ruler, measure the board's width (outer edges of the 5 squares across, about 150 mm) and height (7 squares down, about 210 mm) to the nearest 0.5 mm. Write both down. These numbers set the scale; a printer that enlarges the page a few percent is then handled without changing the algorithm. If the width and height disagree by more than about 5 percent in scale, reprint.
2. **Get the truth.** Tape-measure the door's width at the height where you will tap, to the nearest 1/16 in (or 1 mm). Measure twice; if the two readings differ, measure a third time and record all of them.
3. **Tape the board** flat on the door, near the middle, with no curl or crease.
4. **Take the photos** with the iPhone's normal Camera app (1x lens, not 0.5x). At least these five; more is better:
   - 1.5 m away, square to the door (0 degrees), normal room light
   - 1.5 m away, about 30 degrees to one side
   - 3 m away, square to the door
   - 3 m away, about 30 degrees to one side
   - 1.5 m away, square, dim light
   Keep the whole board in the photo, and both door edges.
5. **One failure check.** One more photo where you will tap an end on the door frame or the wall beside the door (not on the door's surface). It is expected to be wrong; it shows why the same-flat-surface rule matters.
6. **One edge check (decides whether lens calibration is needed).** One photo at 1.5 m with the door near the side of the frame instead of the centre.

## Getting the photos to the computer without opening the network
1. iPhone: Settings, Camera, Formats, choose "Most Compatible" before taking the photos (JPEG instead of HEIC).
2. Copy the photos to this computer by cable (Windows Photos, Import) or by emailing them to yourself. Put them in the test folder's `photos` folder.
3. On this computer, start the demo, make a phone link for a job, and open that link in this computer's browser (127.0.0.1). Choose "The printed measuring board", enter the measured board width and height, use "Take the photo" to pick each file, tap the two door edges at the same height, and send.
4. Board photos are sent at up to 3200 px (other photos stay 1600 px).

Delete the test photos afterwards (desktop: the job's site photos; phone: the camera roll; the copies in the test folder) unless you decide to keep them.

## Results table (facts only)
| # | Distance | Angle | Light | Board found | Corners | Square px | Fit (mm) | App result | Tape | Error (mm) | Error (%) | Confidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.5 m | 0 | normal | | | | | | | | | |
| 2 | 1.5 m | 30 | normal | | | | | | | | | |
| 3 | 3 m | 0 | normal | | | | | | | | | |
| 4 | 3 m | 30 | normal | | | | | | | | | |
| 5 | 1.5 m | 0 | dim | | | | | | | | | |
| F | 1.5 m | 0 | normal, end off the door | | | | | | | | | |
| E | 1.5 m | 0 | normal, door near the photo edge | | | | | | | | | |

Error = app minus tape. Percent = error divided by the tape value, times 100. Corners, square px, and fit are in the overlay photo's caption under Site photos on the desktop Measure page.

Board measured: width ______ mm, height ______ mm. Door by tape: ______ (readings: ______).

## What the result decides
- Photos 1 to 4 within about 2 percent: the hypothesis holds for this phone and setup; next is a test on a real wall with a contractor. It is still not "contractor-grade" until repeated on other surfaces.
- "Board not found" at 3 m: record it. Options (not decided): a board with fewer, larger squares, or closer photos.
- Photo E clearly worse than photo 1: lens distortion matters; per-phone calibration (research recommendation R4) becomes worth building.
- Never present a photo size to a customer as exact. It is an estimate until confirmed.
