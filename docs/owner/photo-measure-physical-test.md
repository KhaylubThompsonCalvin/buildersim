# Photo measurement with the printed board: physical accuracy test

Status: NOT RUN. Written 2026-10-14 (research run manors-20261014-9b831d).

The automated tests use rendered images, so they prove the geometry and nothing more. Until this test is run on a real phone against a tape measure, the accuracy of photo measurement is unknown. Every photo size stays unverified until someone confirms it on the desktop, whatever this test shows.

## What is being tested
Hypothesis (research finding F13, not a promise): with the board taped flat on a door and the camera roughly square to it, the door's width comes out within about 2 percent of a tape measure.

## You need
- The board: on the desktop Measure page, choose "download the measuring board" and print it at 100 percent (Actual size), never "Fit to page".
- A ruler and a tape measure.
- One interior door (closed), and tape.
- The phone you will use. Write down its model (Settings, General, About, Model Name).

## Steps
1. **Check the print.** Measure the 100 mm line and one square with the ruler. Write both down. If a square is not 30 mm, enter what you measured in "One printed square (mm)" on the phone page every time.
2. **Get the truth.** Tape-measure the door's width at the height where you will tap, to the nearest 1/16 in. This is the true value.
3. **Tape the board** flat on the door, near the middle, with no curl or crease.
4. **Take the photos.** Fill the table below. At least these five; more is better:
   - 1.5 m away, square to the door (0 degrees), normal room light
   - 1.5 m away, about 30 degrees to one side
   - 3 m away, square to the door
   - 3 m away, about 30 degrees to one side
   - 1.5 m away, square, dim light
   Keep the whole board in the photo. For each photo choose "The printed measuring board", wait for "Board found", tap the two door edges at the same height, and send.
5. **One failure check.** Tap one end on the door frame or the wall beside the door (not on the door's surface). Record the result: it is expected to be wrong, and the record shows why the "same flat surface" rule matters.
6. **Read the results** on the desktop Measure page. Do NOT confirm these test sizes on a real job.

## Two ways to get the photos to the computer
- **Over Wi-Fi (needs your permission each time):** the demo's LAN mode with the temporary firewall rule, as in the 2026-10-14 iPhone test, then cleanup.
- **Without opening the network:** take the photos with the phone's normal camera, copy them to this computer (cable, email to yourself, or iCloud), open the phone link in this computer's browser at 127.0.0.1, and use "Take the photo" to pick each file. iPhones may save HEIC files: set Settings, Camera, Formats to "Most Compatible" for the test, or export as JPEG. The page shrinks each photo to 1600 px before sending, as it does on the phone.

Delete the test photos afterwards (desktop: the job's site photos; phone: the camera roll) unless you decide to keep them.

## Results table (fill in by hand; facts only)
| # | Distance | Angle | Light | App result (ft) | Tape (ft) | Error (in) | Error (%) | Confidence | Corners | Fit (mm) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1.5 m | 0 | normal | | | | | | | |
| 2 | 1.5 m | 30 | normal | | | | | | | |
| 3 | 3 m | 0 | normal | | | | | | | |
| 4 | 3 m | 30 | normal | | | | | | | |
| 5 | 1.5 m | 0 | dim | | | | | | | |
| F | 1.5 m | 0 | normal, end off the door | | | | | | | |

Error (in) = app minus tape, in inches. Error (%) = error divided by the tape value, times 100. Corners and fit are in the overlay photo's caption under Site photos on the desktop Measure page.

Phone model: ______  Printed square measured: ______ mm  100 mm line measured: ______ mm

## What the result decides
- Errors within about 2 percent on photos 1 to 4: the hypothesis holds for this phone and setup; the next step is a test on a real job surface (a wall) with a contractor.
- Larger errors, or "Board not found" at 3 m: record it as is. Possible next steps (not decided): a larger printed board, sending photos above 1600 px, or a one-time camera calibration.
- Never present a photo size to a customer as exact. It is an estimate until confirmed.
