# Materials for one 4-slot shelf

Weight does the counting (it is the more accurate sensor in the study). The camera is kept as an add-on: it names
boxes that land in the wrong slot, reads printed expiry dates, and counts the boxes it can see.

**Prices are indicative, not quotes.** They come from web search results on 17-18 December 2026 and were not checked
on each shop page. Several items were out of stock. Get real quotes before you put any of this in the feasibility
study, and mark those prices MEASURED.

## How product names get onto the board

* **Each slot's product name is typed in once, at setup**: `name 1 Biogesic 500 mg (box of 10)` on the ESP32's serial
  monitor, or the **Rename** button on the slot's card in the dashboard. The dashboard shows that name next to the
  count, and a wrong-product alert names the product it looks like. Weight alone is enough for this; the camera is
  not needed to name the slot's own product.
* **The camera names what does not belong.** When a box of another product lands in a slot, the camera tells which
  product it is ("a Neozep box is in the Biogesic slot"). It also reads expiry dates.
* **To recognise products, the camera has to learn each package.** Take about 50-100 photos of every product's box,
  from different angles and in the shop's light, and train a small recognition model on them. This costs time, not
  money.
* In the simulation, recognising products added almost nothing to *counting* accuracy (report section 9). Its value
  is in naming misplaced boxes and reading dates.

## A. Weight part: does the counting (per 4-slot shelf)

| Item | Qty | What to look for | Indicative price (PHP) | Source |
|---|---|---|---|---|
| 5 kg bar load cell + HX711 kit, with plates, spacers and screws | 4 | One per slot. The kit with mechanical parts saves making plates | ₱885 each (low stock); ₱349 for a kit without plates (out of stock) | [circuit.rocks, with parts](https://circuit.rocks/weight-sensor-scales-kit-hx711-5kg), [circuit.rocks, without](https://circuit.rocks/weight-sensor-kit?tag=level) |
| *Better HX711 board (optional)* | 4 | Separate VCC and VDD pins (spec "option A": 5 V to the load cell, 3.3 V logic), e.g. SparkFun SEN-13879. A generic board works at 3.3 V (option B), with lower sensitivity | US$4.95-11.50 each, imported; no local listing found | [SparkFun](https://www.sparkfun.com/products/13879) |
| ESP32 development board, **ESP32-WROOM-32** (not WROVER) | 1 | DevKitC or DevKit V1. The firmware's pin table is for this module | ₱296 (Lazada) to ₱831 (circuit.rocks DevKitC) | [Lazada](https://www.lazada.com.ph/products/-i15573716991-s133444815264.html), [circuit.rocks](https://circuit.rocks/collections/esp32-devkits) |
| 5 V power adapter, 2-3 A | 1 | For the ESP32 and the four HX711 boards | ₱129-195 (both sold out at the time) | [makerlab](https://www.makerlab-electronics.com/products/9448), [circuit.rocks](https://circuit.rocks/ac-dc-5v-2-4a-switching-power-supply-with-20awg-microusb-cable-raspberry-pi.html) |
| Top and base plates (only if the kit has none) | 4 pairs | Stiff, flat; the box sits on the top plate, the load cell between them. 5 mm acrylic or aluminium | ₱805 per 305 × 625 × 5 mm clear acrylic sheet (2-4 plates per sheet, by slot size); or a local acrylic cutter | [RS Philippines](https://ph.rs-online.com/web/p/plastic-sheets/7698749) |
| Wiring | 1 lot | 4-core cable from each slot to the board, screw terminals or JST plugs, a small perfboard | hardware or electronics shop, to quote | - |
| Enclosure | 1 | Small plastic box for the ESP32 and the four HX711 boards, kept away from heat | hardware shop, to quote | - |
| *Temperature sensor (optional)* | 1-4 | DS18B20 on the load-cell body; not used by the counting logic yet | to quote | - |

**Weight part, listed prices only:** about **₱1,820-4,570 per shelf** (4 kits + ESP32 + adapter), before wiring,
enclosure and, if needed, plates.

## B. Camera part: names misplaced boxes, reads dates (per 4-slot shelf)

| Item | Qty | What to look for | Indicative price (PHP) | Source |
|---|---|---|---|---|
| ESP32-S3 camera board | 1 | More memory than an ESP32-CAM. For reading small print (names, dates) prefer an **OV5640 autofocus** sensor | ₱964 (Lazada, discounted); US$12-20 (Waveshare OV5640, imported) | [Lazada](https://www.lazada.com.ph/products/-i5312658265-s31684813069.html), [Waveshare](https://www.waveshare.com/product/esp32-related/cameras/esp32-s3-cam-ov5640.htm) |
| *Cheaper alternative:* ESP32-CAM (OV2640) | 1 | Fixed focus, 2 MP: fine for seeing hands and counting boxes, weak at reading dates | ₱327-750 | [circuit.rocks](https://circuit.rocks/products/product-2659), [makerlab](https://www.makerlab-electronics.com/products/esp32-cam-wifi-bluetooth-module-with-ov2640-camera) |
| 5 V power adapter, 2 A | 1 | The camera needs its own supply | ₱129-195 | as above |
| Steady white light | 1 | USB 5 V white LED strip along the shelf, so the camera sees the same light all day (glare is its main failure) | ₱799 for 3 m (IKEA, adapter separate); ₱1,210 + VAT for 1 m (RS) | [IKEA](https://www.ikea.com/ph/en/p/kabbleka-led-lighting-strip-with-usb-adjustable-color-80609715/), [RS Philippines](https://ph.rs-online.com/web/p/led-strip-lights/1766771) |
| Camera mount | 1 | Arm or bracket above and in front of the plates, aimed at boxes and hands, **not at faces** | hardware shop, to quote | - |

**Camera part, listed prices only:** about **₱1,890-2,510 per shelf** with the ESP32-S3 board, before the mount.

**Shared by all shelves: a device that runs product recognition.** An ESP32 board is too small to tell many box
designs apart. Use the pharmacy's existing PC or laptop if it has one (no extra cost). Otherwise a Raspberry Pi 5,
4 GB: ₱6,499-6,825 for the board alone (sold out at both local shops at the time), ₱8,389 as a bundle with case,
power supply and SD card ([makerlab](https://makerlab-electronics.com/products/raspberry-pi-5-4gb-8gb-ram-single-board-computer),
[circuit.rocks](https://circuit.rocks/collections/raspberry-pi-5)).

## C. Once, for setting up and testing

| Item | What to look for | Indicative price (PHP) |
|---|---|---|
| Reference mass, about 1 kg | Calibrates each slot (`ref s 1000`). A certified 1 kg class M1 weight costs ₱9,637 ([RS Philippines](https://ph.rs-online.com/web/p/calibration-weights/2102972)). Cheaper: weigh a stable object (a steel block, a sealed bottle) on a calibrated lab scale you can borrow, and use that as your reference | ₱0 (borrowed scale) to ₱9,637 |
| 25+ boxes of each product | To measure each product's weight and spread at setup (`item s`). Use boxes from **at least three deliveries**: the study found that lots differing by 1-2% in weight break counting | from the pharmacy |
| Soldering iron, multimeter, USB cable, screwdrivers | Usually borrowed from the school lab | - |

## D. If the "visual board" is a screen at the shelf (optional)

The dashboard already runs on any phone, tablet or laptop on the pharmacy's Wi-Fi. A spare tablet mounted near the
shelf is the simplest "board". A small screen on the shelf itself is possible: a 2.4-inch ILI9341 SPI display costs
₱831-1,147 ([Ubuy](https://www.ubuy.com.ph/product/TY6EEMV3Y-2-4in-lcd-display-module-with-240x320-resolution-tft-ips-screen-spi-interface-ili9341-driver-compact-mini-monitor-for-stm32-projects),
[Digi-Key PH](https://www.digikey.ph/en/products/detail/displaytech/DT024ETFT-IPS/28961567)). It needs firmware that is
not written yet, and the pins need re-planning, because the ESP32's usual display pins (18, 19) are taken by slot 2.

## E. Brownout-ready setup: closed at night, sometimes dark while open

**When the pharmacy is closed at night,** nothing extra is needed: nobody touches the shelves, and if someone does,
the weight sensors count it in the dark.

**When it is dark while open (usually a brownout),** backup power matters more than the camera:

* **Without backup power** the board, the cameras and the Wi-Fi router go off. The counts are not lost: they are
  saved on the board, and when power returns it compares the weight on the plate with what it saved. If boxes moved
  in the dark, it corrects the count where it can and otherwise flags "recount needed" (scenario 11 in the report:
  10 of 10 runs as expected). But nobody sees the counts during the brownout, and the cameras miss what happened.
* **With a small backup battery per shelf,** counting stays live. **Back up the Wi-Fi router too:** if only the board
  has power, it keeps counting but phones cannot reach the dashboard until the router is back.
* **Runtime, rough estimate (not measured):** one shelf's board with four HX711s plus a camera with infrared lights
  on draws very roughly 2-3 W. A 20,000 mAh power bank holds about 74 Wh, so it should last many hours. Measure the
  real draw on the bench.

**Cameras that see in the dark use infrared (night vision):** infrared lights the shelf with light people cannot see,
and the camera picks it up. In the dark the picture is black and white, so products are told apart by shape and print,
not colour, and some printed dates fade. The pharmacy is open mostly in daylight, so the camera must also give a good
daytime picture. **Buy one night-vision camera first and test it in the pharmacy, by day and in the dark, with your own
boxes** before buying more.

| Item | Per shelf | What to look for | Indicative price | Source |
|---|---|---|---|---|
| Night-vision camera board (replaces the camera board and LED strip in B) | 1 | DFRobot ESP32-S3 AI camera (DFR1154): infrared lights and a 160° lens built in. Its daytime colour is unconfirmed | US$18.90, imported (no Philippine listing found): about ₱1,080-1,210 at ₱57-64 per US$, plus shipping and customs | [DFRobot](https://www.dfrobot.com/product-2899.html?tracking=pyajAg), [DFRobot wiki](https://wiki.dfrobot.com/dfr1154/) |
| *If its daytime picture is not good enough:* a camera with a switchable infrared filter | 1 | Colour by day, infrared at night, e.g. an OV5640 IR-cut module; needs its own board and infrared lights, and automatic switching on these boards is unconfirmed | about US$40 for the camera module alone, imported | [OZRobotics](https://ozrobotics.com/shop/ir-cut-camera-module-hd-5mp-esp32/) |
| Backup battery (mini DC UPS or power bank that charges and powers at once) | 1 | 5 V output for the ESP32 and the camera | ₱909-1,095 | [Lazada](https://www.lazada.com.ph/trending/Uninterrupted-Power-Supply-Best-Price/8672076), [Datablitz](https://ecommerce.datablitz.com.ph/products/ske-b300c-6600mah-30w-2-5a-mini-dc-portable-ups-power-bank) |
| Backup battery for the Wi-Fi router | 1 for the shop | Match the router's adapter: many routers need 12 V | ₱1,095-2,675 | [Datablitz](https://ecommerce.datablitz.com.ph/products/ske-b300c-6600mah-30w-2-5a-mini-dc-portable-ups-power-bank), [Winland](https://winlanddepot.com/products/panther-by-winland-mini-dc-ups-36w-5v-9v-12v-poe-for-wifi-router-modem-biometrics-cctv-cameras) |

Check each backup battery's output voltage against the device before buying: the ESP32 boards need 5 V, and many
routers 12 V. Exchange rate: sources disagreed (₱57-64 per US$ on 18 December 2026:
[Wise](https://wise.com/us/currency-converter/usd-to-php-rate), [Investing.com](https://ca.investing.com/currencies/usd-php)).

**Four shelves, brownout-ready, listed prices only:**

| Part | Cost |
|---|---|
| Weight part, 4 shelves (A) | ₱7,280-18,280 |
| 4 night-vision cameras + 5 V adapters | ₱4,830-5,620, plus shipping and customs |
| 4 backup batteries, one per shelf | ₱3,636-4,380 |
| Backup battery for the router | ₱1,095-2,675 |
| **Total** | **about ₱16,800-31,000** |
| Shared device for product recognition | ₱0 with the pharmacy's PC, up to ₱8,389 |
| Phone app (the dashboard on the staff's phones) | ₱0 |

**How many cameras:** for counting alone, none are needed if staff put misplaced boxes back every day (weight alone
stayed near 99% over five simulated days). If misplaced boxes stay on the shelf, use one camera per shelf where that
happens (weight + camera held 97% by day 5, weight alone 84%). Reading expiry dates needs the camera close: roughly,
a 2-megapixel camera covering 2 m of shelf sees a 3 mm digit as 2-3 pixels (unreadable), covering 50 cm about 10.

## Totals, listed prices only

| Configuration | Per 4-slot shelf | Not included |
|---|---|---|
| Weight only | ₱1,820-4,570 | wiring, enclosure, plates if not in the kit |
| Weight + camera | ₱3,710-7,080 | the above, camera mount, the recognition device (₱0-8,389, shared) |
| Once per project | ₱0-9,637 | reference mass |
| 4 shelves, brownout-ready (section E) | ₱16,800-31,000 | the shared recognition device, mounts, import shipping and customs |

These ranges come from listings that were partly out of stock. They are good enough to say the hardware for one
shelf costs a few thousand pesos, not tens of thousands; they are not good enough for a payback calculation.
