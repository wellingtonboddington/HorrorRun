# Wokwi checks (wiring, HX711 protocol, state machine, restart, dashboard)

Wokwi is **not** an accuracy test (spec section 7): its HX711 part has only 5 kg, 50 kg and
gauge types, reads 0-2,100 raw for 0-5 kg (about 2.4 g per count) and has no documented noise,
drift or creep model.  The Python simulator is the evidence source.

The `wokwi` PlatformIO environment (`-DWOKWI=1`) therefore:
* uses a demo calibration (K = 0.42 counts/g, 100 g boxes) so no setup is needed;
* paces reads at 10 SPS (Wokwi's HX711 is always ready);
* disables the "same value 10 times" fault, because Wokwi readings are noise-free;
* joins the `Wokwi-GUEST` Wi-Fi so the dashboard can be opened through the Wokwi gateway.

Run locally (needs PlatformIO and the Wokwi CLI with a WOKWI_CLI_TOKEN):

    pio run -e wokwi
    wokwi-cli --scenario wokwi/count_and_low_stock.yaml --timeout 120000
    wokwi-cli --scenario wokwi/misplaced_item.yaml --timeout 120000

Or open the folder in VS Code with the Wokwi extension and drag the load sliders by hand.

Status: written and syntax-checked against the firmware's serial output format; **not yet run**
in Wokwi (the build machine had no access to the PlatformIO registry or Wokwi).
