# M-DOT-15 PCB 2: legacy LED control investigation

Investigation date: December 6, 2026. This is an analysis of vendor host code,
the current library and a previously captured installation configuration.
The initial analysis sent no CAN/MQTT control commands, module configuration
writes or firmware updates. A subsequent user-authorized output-10 hardware
probe is recorded below. Direct RGB control remains unresolved.

## Scope and evidence

The installation snapshot identifies **Panel Salon, CAN `0x000021E1`**, as model
27, PCB 2, software 10032, device protocol 11. Its legacy Info3 response advertises
15 binary inputs, 15 binary outputs, 32 flags and six temperature channels.
The panel's 28 stored rules were read on December 2, 2026 at
20:15:42.113826 UTC. These are captured device data, not a new scan or a guarantee
that the installation has remained unchanged since that read.

Sources inspected:

- `aioampio/controllers/panel_lights.py`, `controllers/switches.py` and
  `controllers/lights.py` from the local aioampio 2.11.0 checkout.
- The user-supplied AmpioCAN 5.0.0.7300 installer, including `AmpioCAN.exe`,
  `konfigurator.dll`, `U027.dll` and `Komfunc22.dll`, through static disassembly.
- The user-supplied SmartHomeManager 1.3.0 JAR's
  `smarthomemanager/Urzadzenie.java`, especially `add_to_set_maska()` and
  `addToSetFlag()`, recovered in the earlier decompilation.
- The [official Designer bundle](https://designer.ampio.com/assets/App-0_t3yqlJ.js),
  downloaded again on December 6. SHA256:
  `a548d0d3874a21fba8ec1a424ff7eb5cbb9bfcb1cfb408d9cc3136fa3fe956ad`.
  It is byte-identical to the December 2 research copy.
- `ampio-discovery/discovery.conditions.json` in the sibling checkout, decoded
  using the bounded vendor-derived action parser. Its source CAN frames and raw
  rule bytes remain available in that checkout.

Addresses below are preferred PE virtual addresses, not offsets in a CAN frame.
Prior research is in the sibling knowledge base:
[M-DOT-15](https://github.com/kstaniek/ampio-kb/blob/main/devices/mdot15.md),
[AmpioCAN](https://github.com/kstaniek/ampio-kb/blob/main/reports/ampiocan.md),
[SmartHomeManager](https://github.com/kstaniek/ampio-kb/blob/main/reports/smarthomemanager.md).

## Why the existing commands are insufficient

The current panel controller uses the following logical payloads inside the
F22 CAN envelope:

```text
symbol RGB:  0C 07 03 50 01 R G B MASK_LE24
status RGB:  0C 07 03 60 01 R G B MASK_LE24
status on:   30 F9 FF CHANNEL_ZERO_BASED
status off:  30 F9 00 CHANNEL_ZERO_BASED
global gain: 0C 07 03 B0 SYMBOL_PERCENT STATUS_PERCENT
```

The color and gain commands use the vendor's **condition-action test** wrapper.
In `AmpioCAN.exe`, `ConditionFunctionExecute` at `0xB26808` checks the device
protocol at `0xB2688C`. Protocols >=22 call the real implementation at `0xB05C80`.
Older protocols call `0xAFAF50`, which returns success without transmitting.
`konfigurator.dll` also hides the test control below protocol 22.

This establishes a host-side compatibility restriction. It does not prove that
the panel lacks native LED actions, or enumerate every firmware command.
Changing only the RGB bytes or field number does not resolve that restriction.

At the start of this investigation, aioampio 2.11.0 validated the model and field
count but did not preserve the module's protocol in its device configuration.
Consequently, it could not select an output writer by protocol. Its
M-DOT-15 tests prove encoding and HA import using mocked transmission; they do
not establish physical LED control on this board.

There are additional differences that a future legacy profile must preserve:

- The captured color actions use **RGB**, followed by a **two-byte** field mask
  for fifteen outputs. The current controller always writes a three-byte mask.
  A stored-action format is not automatically a direct-command format.
- The captured `B0` actions contain **three** percentages: symbol, status and
  LCD. The current convenience API writes only symbol and status percentages.
  A legacy implementation must establish how to retain the LCD setting.
- Binary output enable and status color are distinct operations in the stored
  rules. An output feedback bit is not RGB or physical brightness feedback.

The current Designer's legacy model table adds the model-27 panel functions only
for **PCB 3**. It does not declare that profile for PCB 2. This helps explain
missing editor functionality, but is not evidence that PCB 2 has no LED hardware.
The [official module manual](https://help.ampio.com/en/modules/m-dot-15/)
describes RGB symbol backlighting and separate status indicators without a
revision-specific wire protocol.

## What the actual panel rules establish

The existing configuration contains native actions that the generic test path
does not expose for this protocol:

| Rules | Stored action | Meaning recovered from the vendor serializers |
| --- | --- | --- |
| 1-2 | `B0 64 64 64` / `B0 01 64 64` | Symbol gain 100% / 1%; status and LCD 100% |
| 10-17 | `50 03 R G B MASK_LE16` | Copy the predicate result to blue symbol backlighting on selected fields |
| 18, 20 | `60 01 00 FF 00 MASK_LE16` | Set green status color for field 4 / 3 |
| 19, 21 | Timed ordinary-output action, zero times | Toggle output 4 / 3 independently of its color |
| 22-24 | `60 03 R G B MASK_LE16` | Red fields 7/10, green 8/11, blue 9/12, following a predicate on outputs 3/4 |
| 25-27 | Ordinary-output copy actions | Enable the same field groups from that predicate |
| 28 | Event 34 -> `70 02 06 FF` | Existing native buzzer action |

For example, rule 22's action is `60 03 FF 00 00 40 02`: RGB red,
mask `0x0240`, fields 7 and 10. Rule 10 uses
`50 03 00 00 FF 40 00`: RGB blue, mask `0x0040`, field 7.

These records demonstrate that the panel stores LED actions. Their presence and
successful decoding alone do not prove a new externally callable RGB command.
They also explain why an HA write could be replaced by native logic later.

Outputs **3 and 4** are referenced by other modules' lighting rules as well as
the panel's own group/status rules. They must not be treated as isolated test
LEDs. No external rule referencing output 10 was found in the captured readable
records, but the snapshot has one unavailable module and is several days old.
Field 10 itself can be overwritten by the panel's group rules.

## Concrete control paths to investigate

### Legacy binary status control

SmartHomeManager's `add_to_set_maska()` explicitly uses this logical array
command for protocol >=11, apart from documented other-model exceptions:

```text
00 OUTPUT_MASK_LE_N VALUE_U8 TIME_LE24
```

The mask width comes from the advertised output count, not the touch count.
For this panel it is two bytes. A field-10 candidate derived from that code is:

```text
on:  00 00 02 01 00 00 00
off: 00 00 02 00 00 00 00
```

These are **experimental candidates**, not instructions to paste into a live
MQTT client. The hardware probe below did not establish working control.
They target logical output 10 and cannot set arbitrary RGB values
or independently establish symbol-backlight control. Physical acceptance must
include the output feedback bit, the actual LED and interactions with native
rules. The generic server `/raw` route adds F22 fragmentation; it does not
translate a modern LED payload into this older command.

### Native actions triggered from HA

This is the strongest practical route for a limited first implementation:

1. Retain all existing panel rules and back them up.
2. Allocate unused classic event numbers after a fresh installation-wide review.
3. Configure panel-local rules for explicit symbol/status color presets, on/off
   and, if required, global gains including LCD preservation.
4. Send those events through the existing `ampio.send_event` HA action.
5. After physical acceptance, expose preset controls or an on/off entity whose
   capabilities accurately reflect the configured native rules.

This avoids the unsupported test wrapper. It requires a reviewed native panel
configuration change and does **not** by itself provide arbitrary RGB selection
from an HA color picker. Event 34 is already used; no event numbers were reserved
or reassigned in this investigation. Classic events avoid relying on unverified
Ampio 2.0 value matching in protocol-11 rules.

An alternative is a native rule triggered by a dedicated binary flag, which
can provide state feedback. That also requires a confirmed legacy flag writer:
the current switch controller emits `2F F9 ...`, whereas SmartHomeManager and
the server implement `01 00 MASK_LE32 VALUE_U8 TIME_LE24`. Merely exposing a
flag switch in HA is not proof that its write command works on this revision.

### A separate legacy transport finding

`FunctionExecute` is distinct from `ConditionFunctionExecute`. In
`AmpioCAN.exe`, the generic wrapper at `0xB26E5C` selects `0xAFB054` below
protocol 22. That implementation constructs an older length/checksum buffer
and calls the transmitter with command `0x11` at `0xAFB273`. The modern overload
at `0xB06F3C` instead uses selector `0x50` and the newer generic transport.

This is a real older execution path, but no matching panel RGB argument builder
was established for it. In particular, its generic selector `0x50` must not be
confused with the color action family `0x50`. Replacing the F22 envelope with
this older envelope is not a validated fix.

## Acceptance before enabling support

The next hardware check should isolate one reviewed field, preserve its initial
output state and observe both CAN feedback and visible behavior. It should
first establish legacy binary output control, then independently establish color
and symbol control through a supported native action path. Global gains, LCD
brightness and native overrides need separate checks.

Only after that should aioampio gain a revision-aware control profile, followed
by HA capability/editor changes. The model-27 editor restriction must not be
removed solely because a new candidate payload encodes successfully. Direct RGB
support remains a separate goal if preset/native-rule control is implemented.

Offline verification in this investigation checked the 28 panel records and
the mask/gain distinctions above. All **37 existing native-action decoder tests**
passed in the sibling discovery project. No physical acceptance is claimed.

## Authorized output-10 hardware probe

On December 6, 2026, following the user's explicit request to test field 10,
the panel was read again through the configured remote MQTT broker. Fresh
Info3 data confirmed 15 outputs. The 28 native rule bodies were byte-identical
to the earlier snapshot. The physical button was not pressed, and output 10
was initially off.

Only the two-byte mask `00 02` was used for control. No physical button event
was simulated. Two four-second activation attempts used these logical payloads,
each followed by an explicit OFF and a three-second observation window:

| Phase | Payload |
| --- | --- |
| Legacy value 1 | `00 00 02 01 00 00 00` |
| OFF | `00 00 02 00 00 00 00` |
| Legacy value 255 | `00 00 02 FF 00 00 00` |
| OFF | `00 00 02 00 00 00 00` |
| Restore initial OFF | `00 00 02 00 00 00 00` |

An independent Waveshare TCP receive connection observed **all 25 addressed
CAN fragments**, five per transaction, from source `0x0F000000` to destination
`0x000021E1`. Fragment sequence, reassembled payload, checksum and the single
selected output were checked. All MQTT publications also received PUBACKs.
This verifies submission to the observed CAN stream, not execution by the panel.

Four observed `FE 0F` broadcasts were ten seconds apart and all contained
`FE 0F 00 00 00 00 00 00`. One was within the value-1 activation window, so that
attempt did not produce an enabled output feedback bit at that observation.
There was no `FE 0F` sample inside the four-second value-255 activation window;
its transient behavior cannot be concluded from periodic feedback alone.
The final fresh broadcast confirmed output 10 off, matching its initial state.
Visual confirmation of the LED behavior is requested separately from the user.

No configuration or firmware writes were sent. A subsequent fresh read verified
that all 28 native rule bodies remained byte-identical to the pre-test read.
The probe does not establish a working legacy output profile and does not test
arbitrary RGB color selection.
Sanitized frame evidence and verification results are retained locally under
`/tmp/ampio-mdot15-led-20261206/`.

## Follow-up with a user watching field 10

The user subsequently authorized further runtime commands and confirmed that
the panel was visible. Two additional output-control paths were tested with
12-second requested ON windows and explicit OFF/initial-state restoration:

| Trial | ON | OFF | Source of encoding |
| --- | --- | --- | --- |
| A, addressed mask | `14 FF 00 02` | `14 00 00 02` | SmartHomeManager's older single-frame output branch |
| B, addressed index | `15 FF 09 00` | `15 00 09 00` | Indexed ordinary-output writer; zero-based channel 9 |

Both trials produced the same important feedback sequence from `0x21E1`:

```text
FE 0F 00 00 00 00 02 00    output 10 enabled
FE 0F 00 00 00 00 00 00    output 10 disabled again
```

The second broadcast followed before the test script's explicit OFF command.
An independent receive connection observed both the addressed commands and the
panel's broadcasts. All other output bits remained off. The user reported no
visible LED change in either trial, and final feedback confirmed initial OFF.

These observations establish a working command path for the **logical output
bit**, not a working sustained or colored LED. The stored rule 25 copies the
predicate on local outputs 3/4 to outputs 7/10, while rule 22 assigns red status
to the same fields. Both outputs 3/4 were off during the tests. This is a strong
explanation for the immediate reversal, but causality has not been isolated by
disabling a rule. No such configuration change was made.

MQTT arrival timestamps put the ON/OFF observations about 10 ms apart. They are
host receive timestamps, not an instrumented measurement of electrical LED
duration; the TCP observer can deliver adjacent frames in one buffered read.

At the user's request, a separate blue-symbol command was sent only for field
10, without a binary status command or global brightness change:

```text
0C 07 03 50 01 00 00 FF 00 02
```

Its six F22 fragments were independently observed on CAN. The user confirmed
**no visible backlight change**. This trial used the two-byte field mask found
in the stored fifteen-field action layouts. A subsequent comparison used the
library's standard three-byte mask (`... 00 02 00`). All seven fragments were
independently observed on CAN, and the user again confirmed **no visible change**.
Reversing status output 10 does not by itself explain failure of the separate
symbol-color command.

The next color acceptance test needs a native action that this firmware can
actually execute, for example a reviewed panel-local event-to-blue-backlight
rule. This requires a separate native configuration change. The direct RGB
command contract remains unresolved; neither mask variant has physical
acceptance on this module.

## Separate legacy buzzer monitor path

Follow-up inspection of the same official Designer bundle recovered a direct
monitor writer distinct from both the condition-action test and the named-only
`F22_BUZZER` enum entry in the older DLL:

- The supported-function entry `BUZZER_OLD` selects monitor type `BuzzerOld`
  and command selector **9** (`09` hex).
- The `Bnt` monitor dispatcher serializes that type as
  `[selector, 0, tone & 255, time & 255]` and submits it through `Ys`, the
  addressed `/raw` publisher.
- The separate newer `IO_TYPE_BUZZER` monitor uses selector 55 (`37` hex)
  and subcommand `E0`. Neither selector is inferred from the DLL's `38` label.
- The current Designer's legacy model-27 declaration remains limited to PCB 3;
  these host encodings do not establish PCB-2 acceptance.

The first panel-local hardware probe used `09 00 06 0A`, followed by the same
bounded API with silent tone 0 and one time tick (`09 00 00 01`). All six F22
fragments were independently observed on CAN. The user did not have time to
listen, so this first trial has **no audible acceptance result**.

A repeat uses three finite `09 00 06 14` pulses, separated by the silent-tone
replacement and pauses, after a five-second lead-in. Duration raw 20 is intended
as approximately two seconds under the legacy editor's 100 ms convention; the
module's physical duration is not established by that UI convention alone.
Only `0x000021E1` is addressed. No installation-wide event is broadcast and no
native rules, module parameters or firmware are written.

After another repetition of the same three-pulse sequence, the user confirmed
**audible sound**. All 18 ON/silent-replacement fragments in the final sequence
were matched against the independent CAN receiver. This gives physical audible
acceptance of the legacy command path on **model 27 / PCB 2 / software 10032 /
protocol 11 / CAN `0x000021E1`**:

```text
09 00 06 14    finite tone 6, raw duration 20
09 00 00 01    bounded silent-tone replacement used after each pulse
```

The confirmation did not measure the duration or individually identify all
three pulses. It also does not separately prove the silent-tone replacement as
an immediate cancellation command, because the finite tone could already have
expired before replacement. Both payloads use the same verified serializer;
broader timing, stop semantics and other tones still need separate acceptance.

The integration's existing `0C 07 03 70 ...` writer is therefore not the only
available buzzer path. The aioampio 2.11.1 changes select the legacy
command automatically for M-DOT-15 with a known device protocol below 22.
Protocol 22 and newer, unknown protocol, and other M-DOT models retain the
existing writer. There is no user-selectable buzzer format setting. The optional
device protocol metadata is preserved from discovery through configuration to
the runtime device; PCB/software are not used to guess an unknown protocol.
The command is not inferred from the `F22_BUZZER=38` enum label and physical
acceptance is not generalized to every M-DOT revision. This result does not
resolve direct symbol/status RGB control.

The local acceptance evidence is
`/tmp/ampio-mdot15-led-20261206/buzzer-old09-hardware-acceptance.json`.

## Isolated field-1 tests

After reviewing the panel rules, the user authorized equivalent tests on field
1. Neither a status/output action nor a symbol-color action selects that field
in the panel's 28 records. Physical button 1 was never simulated: its separate
press condition generates installation event 30.

The addressed mask command `14 FF 01 00` enabled output 1. Unlike field 10, its
`FE 0F` output bit remained on in successive broadcasts. `14 00 01 00` disabled
it. The initial 12-second trial had no user visual observation. During a repeated
trial with a requested 30-second ON window, the user confirmed that the status
LED was lit. This establishes physical status enable on **field 1** with that
command; no particular status color was confirmed.

The repeated trial's MQTT test connection closed before its automatic OFF was
submitted. A fresh connection sent the same single-field OFF command and fresh
panel feedback confirmed all outputs off. The test scripts subsequently gained
continuous receive draining; a passive observer that records callbacks but does
not consume the backend queue can exhaust its bounded receive buffer during a
long trial. The actual closure cause was not separately instrumented.

Two distinct blue-symbol attempts then selected only field 1:

| Field mask | Logical payload | Independently observed fragments | User result |
| --- | --- | --- | --- |
| Two bytes | `0C 07 03 50 01 00 00 FF 01 00` | 6 | No visible color change |
| Three bytes | `0C 07 03 50 01 00 00 FF 01 00 00` | 7 | No visible color change |

No global gain command, native configuration write or button/event simulation
was sent. Rules 1/2 can still alter global symbol brightness independently.
Thus removing the field-10 status conflict supplies a successful binary status
test, but neither direct RGB format has physical acceptance on field 1 either.
Evidence is retained under the same temporary research directory in the
`last-field1-*`, `field1-recovery-off.json` and `last-blue-symbol1*` files.

## Further legacy FunctionExecute investigation

The user subsequently reported that symbols 1 and 2 were visibly white at 100%
brightness. This excludes low brightness as the explanation at that observed
moment; it does not measure the gain during earlier probes. No decoded local
symbol-color action selects either field.

The current Designer's `BACKLIGHT_RGB_OLD` declaration supplies a condition
serializer, but has no direct monitor-command mapping comparable to the verified
`BUZZER_OLD` mapping. Its test-action helper still constructs `0C 07 STATE ACTION`.
The inspected legacy `MonitorSetStateValue` implementation (`0xAFC7B4`) contains
no RGB branch, and `MonitorSetStateMaskValue` (`0xAFCC10`) is a false-returning
stub. These findings describe those host paths, not all firmware capabilities.

A separate, older `FunctionExecute` transport has now been reconstructed offline:

- The protocol-selection wrapper at `0xB26E5C` selects `0xAFB054` below protocol
  22. Its byte-array argument is passed unchanged to that serializer.
- `0xAFB054` builds a length/checksum buffer and calls packet sender `0xAF9D58`
  with command **`0x11`**. This is a CAN command after the addressed destination,
  not an F22 logical payload prefix or an MQTT `/raw` message.
- For input byte array `A` of length `N`, the intermediate stream is
  `K, N+2, A..., SUM_BE16`, where `SUM = N+2+sum(A)` modulo 65536 and
  `K = ((N+2)//2)+1`, following the original instructions exactly. The helper
  at `0x7D0E24` **inserts** the `K` byte at index zero; it does not replace the
  existing length byte. Packet bodies are `11, SEQUENCE, BYTE0, BYTE1`, with
  zero padding in the final pair when necessary. The firmware meaning of `K`
  is not assumed to be the total number of transmitted frames.

For the proposed native action `50 01 00 00 FF 01 00` (force blue, field-1 mask),
the original serializers produce these six addressed CAN data fields:

```text
000021E1 11 00 05 09
000021E1 11 01 50 01
000021E1 11 02 00 00
000021E1 11 03 FF 01
000021E1 11 04 00 01
000021E1 11 05 5A 00
```

This is a **candidate probe**, not a confirmed legacy RGB command. A caller
connecting this API to the panel's native color-action serializer has not been
identified. A stored color action and a generic transport do not by themselves
establish that their formats can be combined or that firmware 10032 executes
that combination. No hardware payload was sent in this investigation.

The offline harness executes the actual x86 instructions of `0xAFB054` and
`0xAF9D58`, with explicit Delphi buffer, interface, transport, and receive stubs.
It checks 64 input lengths plus three action examples: **67 vectors**, with
133,382 instructions/stubs. The emitted lengths, payload preservation,
sequencing, padding, and additive checksum match an independent Python formula.
Responses are synthetic `0F 00`, not acknowledgements from the panel.

The harness and results are retained at:

- `/tmp/ampio-mdot15-led-20261206/emulate_legacy_function.py`
- `/tmp/ampio-mdot15-led-20261206/legacy-function-emulation.json`

The inspected executable SHA-256 is
`d71e3d3f712e9a445089452b6aed0fa376387ebdd71f64259eccccc1d5700bb3`.
Reproduce without a hardware or network connection:

```bash
rtk proxy /tmp/ampio-rdn-meteo/venv/bin/python \
  /tmp/ampio-mdot15-led-20261206/emulate_legacy_function.py
```

The DLL also serializes default symbol RGB as part of the panel's basic
parameters. That configuration path is separate from runtime color control;
no basic parameters, native conditions, firmware, or production integration
were changed here. The published module manual confirms configurable RGB
symbol illumination but does not document a revision-specific wire command:
<https://help.ampio.com/en/modules/m-dot-15/>.

### Physical result of the legacy FunctionExecute candidate

The user authorized the field-1 probe and then requested an identical repeat.
Each trial sent the six blue-action frames above, waited approximately 30
seconds, and sent the corresponding six white-action frames. All 12 frames in
each trial were independently observed through the receive-only CAN gateway.
No touch input or installation event was simulated.

During the repeat the user explicitly reported **no visible change** and that
the symbol remained white. Both the blue and white submissions received a
panel-origin `0F 00` response, independently captured on CAN after their final
fragment. AmpioCAN's inspected response handler treats that response as success.
This supports acceptance of the generic transfer, **not execution of the intended
RGB action or a matching firmware action format**. The legacy transport should
therefore not be added as a working RGB controller based on these probes.

The post-test read confirmed that all 28 native records were unchanged and all
binary outputs were off. No test connection or capture was left running.
Repeat evidence:
`/tmp/ampio-mdot15-led-20261206/legacy-function-symbol1-1796573272718548965.json`.
The first trial's visual result remains unconfirmed because the user requested
a repeat instead of reporting an observation.

## Original U027 RGB serializer and separate F22 execution probe

The next investigation executed the original `U027.dll` basic action serializer
at `0x7ACB34` and its mask-copy helper at `0x807058` in an offline Unicorn process.
GUI selection/text and Delphi runtime/buffer boundaries were explicit stubs.
The original class getter at `0x7ACFFC` supplied the action mode. Static tracing
of the panel action builder at `0x83A96A` and `0x83A9D5-0x83A9E5` identifies the
backlight action prefix as `50`.

For RGB type 10, the original serializer emits `MODE, R, G, B, MASK...`.
Sixty combinations of four mode indices, five selected fields, and three colors
matched that layout. Thus the previous field-1 blue action
`50 01 00 00 FF 01 00` matches this DLL serializer's output for those inputs;
this follow-up did not discover a different RGB byte order or remove the mask.
The mask bytes were supplied to the editor as an explicit two-byte field mask;
the mask-copy helper was original code, while the upstream GUI selection-to-mask
calculation was outside this harness.

The DLL SHA-256 is
`7a15a861fe7513eac3897f12389e1d27c573a3f63a83bc9cca38e4bb3afb4e7a`.
The harness executes 20,880 instructions/stubs without a socket or CAN backend:

```bash
rtk proxy /tmp/ampio-rdn-meteo/venv/bin/python \
  /tmp/ampio-mdot15-led-20261206/emulate_u027_rgb.py
```

Results: `/tmp/ampio-mdot15-led-20261206/u027-rgb-emulation.json`.

A separate executable path, `0xB06F3C -> 0xB06CF0`, prefixes its byte-array
argument with F22 selector `50`, rather than the condition-test wrapper `0C 07`
or the older `11` transport. The literal selector is at `0xB06F61` and the
append call is at `0xB06D50`. Combining it with the original native action yields
these **candidate** logical F22 payloads:

```text
5050010000FF0100    blue symbol 1
505001FFFFFF0100    white symbol 1
```

The vendor's protocol-selection wrapper chooses the older sender below protocol
22. Consequently, this F22 variant is an explicit compatibility hypothesis for
protocol 11, not a vendor-supported path established by the host selection code.
Likewise, an end-to-end caller connecting the generic FunctionExecute argument
to this panel action serializer remains unproven.

The user requested further DLL research and another physical attempt. The
opt-in probe selects only the field-1 symbol, sends five blue fragments, waits
approximately 30 seconds, then sends five white fragments while continuously
draining MQTT receive traffic and independently capturing CAN. Its default mode
only prints the intended frames:

```bash
rtk proxy /tmp/ampio-rdn-meteo/venv/bin/python \
  /tmp/ampio-mdot15-led-20261206/probe_f22_function_symbol1.py
```

In the completed F22 `50` probe, all ten addressed frames were independently
observed on CAN, including the white restoration sequence. No `0F 00` response
was captured for this variant; fresh periodic panel state remained available.
The post-test read confirmed all 28 native records unchanged and all binary
outputs off. Visual acceptance was still awaiting the user's observation when
this result was recorded. No working RGB implementation or release was made.
Evidence:
`/tmp/ampio-mdot15-led-20261206/f22-function-symbol1-1796573609343175790.json`.

The user later requested an identical F22 `50` repeat and confirmed that symbol
1 **remained white**, without a visible color change. All ten blue/white
fragments were independently observed on CAN, and the restoration sequence
completed without a transport error. This variant therefore has a negative
visual result on the tested panel; it is not a working RGB control path.
The fresh pre-test read still contained the same 28 native records.
Repeat evidence:
`/tmp/ampio-mdot15-led-20261206/f22-function-symbol1-1796585229463681905.json`.

## Global base-color parameter test: unresolved restoration discrepancy

**Further configuration writes are disabled in the probe. Exact restoration of
all raw readback bytes was not established. Do not repeat this test until the
remaining discrepancy is understood.**

Two read-only addressed `0C 80` requests returned identical 128-byte basic
parameter blocks, with valid legacy packet checksums. The original SHA-256 is
`a460e9cb5734ded6124ecd22aa9ea83900be983d1968b6ed2eee80520ce13cf7`.
The original binary backup remains at:
`/tmp/ampio-mdot15-led-20261206/basic-params-backup-a460e9cb5734ded6124ecd22aa9ea83900be983d1968b6ed2eee80520ce13cf7.bin`.

The DLL's model-27 basic parameter parser (`0x86345C`) and serializer
(`0x864A8C`) place the symbol base RGB at offsets 1-3. Those bytes were white
(`FF FF FF`). The selected-field mask at offsets 29-30 was `7F FF` (all fifteen
fields); the touch-lock mask at 31-32 was zero. Byte zero is a bit field, not a
record length. Other bytes were retained without reserializing the configuration.

The original AmpioCAN parameter-block writer (`0xAF9564`) and packet sender
(`0xAF9D58`) were executed offline for the original block, its two-byte blue
patch, and an ascending-byte pattern. The original instruction paths emitted
66 addressed `0C` frames per 128-byte block, including index and checksum.
Runtime, logging, transport, and acknowledgement boundaries were explicit stubs;
responses were synthetic. `SendBasicParams` at `0xAFE778` then sends addressed
`0C FF` after a successful block transfer. This is a parameter write/commit path,
not firmware upload. Harness and results:

- `/tmp/ampio-mdot15-led-20261206/emulate_basic_params_write.py`
- `/tmp/ampio-mdot15-led-20261206/basic-params-write-emulation.json`

The user approved a temporary global blue base-color test and confirmed that
symbols 1 and 2 **remained white**. Parameter readback did contain the requested
blue RGB, but differed from the prepared block at additional offsets. The probe
therefore aborted before its planned observation delay and attempted the exact
original parameter write twice. Each block received a panel-origin `0F 00`, and
all 208 transmitted frames across the test, reads, and recovery were independently
observed on CAN. No reset or firmware update was performed.

Subsequent reads confirm:

- Base RGB is white again. Offsets 0-34 match the original exactly.
- Offsets 36-79 also match the original exactly.
- Offset 35 reads `00` instead of original `FF`. The inspected DLL parser routes
  this position to the LCD screensaver dimming control (`+0x470`, consumption at
  `0x8639E5`). Whether firmware 10032 implements that field is not established.
- Readback offsets 80-127 also differ. Their meaning and persistence have not
  been established; they must not be declared harmless padding or volatile data
  merely because they occur at the end of the returned transfer block.
- All 28 native rules remain byte-identical and binary outputs are off.

The original full-block rollback assertion correctly remained failed. A returned
white RGB and unchanged native rules are not proof that every panel setting was
restored. No working global RGB controller was added or released.

Physical evidence and current recovery assessment:

- `/tmp/ampio-mdot15-led-20261206/global-base-color-1796585865273705086.json`
- `/tmp/ampio-mdot15-led-20261206/global-base-color-recovery-status.json`
- `/tmp/ampio-mdot15-led-20261206/basic-params-read-1796585932963608303.json`

The user subsequently confirmed that the panel illumination and LCD looked
exactly as before the test. This is a visual recovery observation, not proof of
byte-for-byte restoration or of the meaning of the remaining readback changes.
The parameter probe remains disabled for physical writes.

## Runtime retries after the user's brightness-rule change

The user changed the SATEL-triggered idle symbol brightness from 1% to 30%,
retaining 100% on motion. A fresh read at 19:47:40 UTC on December 6 confirmed
that rule 2 now contains `B0 1E 64 64`, with the existing 25-second hold.
Rule 1 remains `B0 64 64 64`; status and LCD brightness remain 100% in both
rules. The new user-owned rule set is the baseline for subsequent tests,
rather than the older discovery snapshot. Its separate backup is:
`/tmp/ampio-mdot15-led-20261206/native-rules-baseline-20261206T194740Z.json`.
No previous backup was overwritten or restored over the user's change.

With the user observing symbol 1, two bounded runtime retries sent blue,
waited 30 seconds, and sent white:

| Transport | Independent CAN capture | User observation |
| --- | --- | --- |
| Legacy `11` FunctionExecute | All 12 fragments captured; two panel `0F 00` replies | Symbol remained white |
| F22 `0C 07 03` condition-action test | All 12 fragments captured; no panel `0F 00` reply captured | Symbol remained white |

Neither route acquired visible RGB control after the brightness-rule change.
Transport delivery and a generic success reply still do not establish that the
firmware executed the requested color action. The tests sent no basic parameter
or native-rule writes and did not control binary outputs or simulate touches.
White command sequences completed without transport errors; their transmission
alone is not independent color feedback.

Evidence:

- `/tmp/ampio-mdot15-led-20261206/legacy-function-symbol1-gain30-1796586613176274729.json`
- `/tmp/ampio-mdot15-led-20261206/f22-condition-symbol1-gain30-1796586676249508068.json`

A fresh read at 19:51:30 UTC confirmed that all 28 native records match the
new 30%/100% user baseline byte for byte and that all binary outputs are off.
Post-test evidence:
`/tmp/ampio-mdot15-led-20261206/runtime-gain30-postflight-20261206T195130Z.json`.
Both probe connections and passive CAN captures were closed.

The earlier basic-parameter readback discrepancy remains unresolved. These
runtime retries neither re-enabled parameter writes nor demonstrated full
restoration of that block.

## Accepted native event-to-color test

The user explicitly authorized a temporary native-rule test after both runtime
retries failed. On the same model-27, PCB-2, protocol-11 panel, the user confirmed
that event **200 turned engraved symbol 1 blue** and event **201 returned it to
white**, with the panel looking normal afterward. This is physical acceptance
of a stored-rule route for that field, not a working direct RGB command or a
validated general-purpose HA color controller.

### Preparation and write boundary

A read-only refresh retrieved complete or confirmed empty rule inventories from
60 of the 61 known modules. One initially partial M-DOT-2 read succeeded on retry.
MSENS `00002144` remained unavailable. The observed exact event predicates use
numbers 15-18, 20-23, 30-34 and 40-42; none uses 200 or 201, including their low
bytes. A non-exact buzzer predicate on Panel Sypialnia was retained in the audit.
This audit does not establish that the numbers are unused in unreadable native
rules, server conditions, or production HA automations. These numbers were used
for this bounded experiment and are not reserved integration defaults.

The original 28 rules consumed 548 bytes in five 128-byte flash blocks. Two
16-byte records fit entirely in erased space in block 4; every existing record
and all other bytes were preserved. The new record bodies were:

```text
0962402B0082FFC850010000FF0100   event 200 -> symbol 1 blue, mode on
0962402B0082FFC95001FFFFFF0100   event 201 -> symbol 1 white, mode on
```

Their event headers follow the captured event-34 rule and recovered `event.dll`
layout; their RGB/mask arguments follow the original U027 serializer. Both new
records round-trip through the condition decoder as enabled event predicates
with a backlight action and selected channel 1.

SmartHomeManager's `writeSingleBlock` and AmpioCAN's old flash writer at
`0xABB090` agree on logical payload `0C 02 INDEX_BE16 BLOCK`. The original x86
builder was executed offline for three vectors, stopping at transport boundary
`0xAB35E0`; all bytes matched. Transport, logging and runtime boundaries were
stubbed, without hardware access. The physical transaction used the existing
F22 envelope for this 132-byte payload, producing 67 addressed frames per block.
It did not use the older direct basic-parameter writer.

The panel returned logical `0C 02 00` for both block writes and `0C 03 00` for
both rule reloads. Full readback matched the planned 30-rule area before and
after the first reload; only then was event 200 emitted. After approximately
30 seconds, event 201 was emitted before removing the two test rules. The two
classic broadcasts were `FE 2B C8 00` and `FE 2B C9 00` from controller CAN ID
`0F000000`.

### Recovery and limits

After the color test, the original block 4 was restored and reloaded. Two full
reads matched **all 640 bytes** of the original rule area, SHA-256
`50bd8f8213519b7d06af8fa1712c94c4e4a22ec7c6c02f12547fcf07e694d71f`.
All 28 original records, including the user's SATEL brightness rules at 30%/100%,
were preserved. The latest binary-output broadcast was all off. All 262 outgoing
frames across reads, writes, reloads and events were independently observed on
CAN, with multiplicities checked. Probe and capture connections were closed.

No basic parameters, labels or firmware were written in this experiment. Exact
restoration here applies to the **native-rule area only**; the earlier basic
parameter discrepancy remains unresolved and its write probe remains disabled.
Events 200 and 201 have no added color rules left on Panel Salon after cleanup.
No permanent rule setup, library controller, integration release, commit or
push was performed.

Evidence and reproducible offline preparation:

- `/tmp/ampio-mdot15-led-20261206/native-event-audit-retried-1796586998773706182.json`
- `/tmp/ampio-mdot15-led-20261206/condition-block-write-emulation.json`
- `/tmp/ampio-mdot15-led-20261206/native-rule-trial-plan.json`
- `/tmp/ampio-mdot15-led-20261206/native-rules-original-50bd8f8213519b7d06af8fa1712c94c4e4a22ec7c6c02f12547fcf07e694d71f.bin`
- `/tmp/ampio-mdot15-led-20261206/native-event-symbol1-1796587100371168914.json`

The research script defaults to offline planning. Its `--send` mode was used
only for this explicitly authorized experiment; it requires fresh audit data,
an unchanged original rule area, and a bounded start handshake. It is not a
supported configuration API and must not be copied into an automatic library
initialization path.

## Follow-up across all three direct-command research routes

The user requested a deeper investigation of FunctionExecute, older software,
and the firmware image. This follow-up made no CAN/MQTT connection or panel
change. The native event-to-color test above remains the physical acceptance
result; no additional direct RGB command was discovered or tested.

### Complete current FunctionExecute dispatch

The actual device-interface table is at `0xB23810`. Its entries and original
adjustor thunks resolve as follows:

| Interface slot | Original dispatch |
| --- | --- |
| `D4` | `B23621 -> B26808`, ConditionFunctionExecute |
| `19C` | `B237B1 -> B27140`, FunctionExecute with the default subfunction |
| `1A0` | `B237B9 -> B26E5C`, FunctionExecute with an explicit subfunction |

The default overload sets subfunction `50` at `B27165`. The protocol dispatcher
then either passes it to `B06CF0` for protocol >=22, or intentionally passes only
the supplied array to `AFB054` for older protocols. The missing-subfunction-byte
hypothesis therefore does not explain the earlier legacy trials: the original
older dispatcher itself omits this separate selector.

An extended Unicorn harness executed the original interface thunks, both
overloads, protocol selection and legacy serialization. Modern transport,
device/Info accessors, Delphi runtime, timing/logging and old acknowledgements
were explicit stubs. Across 262 vectors, including protocols 11, 21, 22 and 23,
the supplied legacy RGB action produced the same `11` frames already tested
on the panel. Modern dispatch produced `50` followed by the supplied action,
also matching the separately tested modern generic candidate.

The same harness exercised ConditionFunctionExecute through its actual
interface thunk. At protocols 11 and 21 it returned success without any outgoing
command; protocols 22 and 23 produced the established
`0C 07 03 50 01 00 00 FF 01 00` logical payload. This confirms the vendor host
restriction through executed dispatch, rather than only a static comparison.
It does not prove that the older firmware has no other RGB command.

The unresolved link remains a real native RGB editor caller that passes a
matching argument structure to the old generic FunctionExecute receiver.
These are not interchangeable APIs merely because both accept byte arrays.
No additional header or opcode should be guessed from this experiment.

Reproduce the isolated dispatch checks:

```bash
rtk proxy /tmp/ampio-rdn-meteo/venv/bin/python \
  /tmp/ampio-mdot15-led-20261206/emulate_full_function_dispatch.py
```

Evidence: `/tmp/ampio-mdot15-led-20261206/full-function-dispatch-emulation.json`.

### Initial older-version archive search

The update URL embedded in AmpioCAN leads to the public manufacturer index
<https://downloads.ampio.com/shk/releases/>. Its XML contains 172 version
entries, including `3.5.0.6519` and `5.0.0.6989`, but supplies no installer
download links. Index publication dates must not be treated as independently
verified original release dates. The exact XML and parsed entries are saved in
`/tmp/ampio-mdot15-led-20261206/archive/`.

Bounded checks of conventional public installer filenames and download query
parameters yielded either 404 or the unchanged XML index. No older binary was
obtained, so no historical DLL comparison is claimed. The manufacturer's
[download instructions](https://help.ampio.com/pl/poradniki-instalatora/aktualizacje-manualne/)
direct installers to Ampio Cloud, under Installer > Downloads > System
configurator, using an installer account. Browser access was unavailable in
this session. An older installer or a direct download link was the missing
input at that stage. The user subsequently provided version 6466; its completed
comparison is recorded below. No account credentials were needed.

### Firmware and additional installer components

The existing target-module loader/update path still preserves the opaque
23,936-byte firmware payload. Additional extraction and inspection covered
SecureDataUtils, MonitorSieci, DiagCANFunc22 and DevTypeChange without executing
the DLLs as Windows applications. SecureDataUtils' own handlers manage RFID
cards and PIN codes; its name did not identify a firmware decryptor. The
`encrypt`/`decrypt` methods recovered in ProdukcjaUrzadzenMini at `7FA2D0` and
`7FA308` belong to `ZPlainFirebird` database interfaces, not an identified
module-firmware decoder.

The separate programmer-firmware loader at `AC95F0` was inspected too. It uses
a different file representation and copies its payload into the programmer
stream; no decoder for the target panel image was established there.
Resources in eleven relevant PE files were inventoried for firmware-related
names and Intel HEX records; none yielded an identified unencoded MCU image.
This bounded resource check is not proof that every possible binary embedding
has been excluded.

Common stream decoders were additionally checked at each of the first 128
payload offsets in all five bundled model-27 updates, with bounded output and
memory use: 4,480 attempts across raw DEFLATE, zlib, gzip/auto, XZ/LZMA and
bzip2 returned no complete output of at least 512 bytes. This rules out those
specific stream attempts, not every proprietary compression or transformation.
Neither the cipher/key nor an MCU instruction image was recovered. Consequently
there is still no firmware-derived CAN command table.

Supporting evidence:

- `/tmp/ampio-mdot15-led-20261206/embedded-resource-audit.json`
- `/tmp/ampio-mdot15-led-20261206/firmware-stream-decoder-checks.json`
- `/tmp/ampio-mdot15-led-20261206/programmer-firmware-loader.asm`
- `/tmp/ampio-mdot15-led-20261206/three-route-research-summary.json`

No reset, bootloader entry, firmware write, basic-parameter write, native-rule
write, commit, push or release was performed in this follow-up. The earlier
basic-parameter readback discrepancy remains separate and unresolved.

## Comparison with the user-provided version 5.0.0.6466

The user supplied `AmpioSmartHome-5.0.0.6466-stable-Setup.exe` in Downloads.
The 89,745,124-byte installer has SHA-256
`0ac97a4a130329e969b8577a0a04ff1033a623d828b334038019a06bb6c3d56a`.
Selected files were extracted under
`/tmp/ampio-mdot15-led-20261206/archive/6466/` without running the installer or
starting a full Windows application. The original source file was preserved.

The older executable and module DLL are different binaries:

| File in version 6466 | SHA-256 |
| --- | --- |
| `AmpioSmartHome.exe` | `201f2ca9cd5a41fea971717251a038b7ed21f94e1becbfac2c030edd984830b3` |
| `U027.dll` | `d21e0e91a3d2bca7dc1a565811f9572ecb190b83e3783e70e5980d14ef053c1d` |

The bundled `ampio_T27_P2_S10032.amp`, however, is byte-identical to the one in
7300, including its SHA-256
`67e572b872308796336c1bb1fa22e4787155adef8e690ef09b539137aa76eb22`.
It supplies no different instruction image or firmware container to decode.

### Native RGB arguments

The original basic RGB exporter moved from `7ACB34` in 7300 to `7B16A0` in 6466.
After normalizing call/jump destinations and absolute addresses, the compared
exporter instruction span matches. An adapted Unicorn harness then executed
the actual older exporter, mode getter and mask-copy helper at `80681C`.
With explicit GUI/runtime/buffer stubs, all 60 combinations of modes, colors
and selected fields produce the same `MODE, R, G, B, MASK_LE16` layout.
This is an isolated serializer comparison; it does not execute the full GUI
or independently establish a native-editor-to-direct-command call chain.

### Legacy execution and monitor control

In 6466, `ConditionFunctionExecute` still compares the device protocol with 22
at `AA2F54`; the older branch calls `A7B288`. That handler is the same normalized
success-without-transmission stub as 7300's `AFAF50`.

The original 6466 `FunctionExecute` at `A7B38C` and packet sender at `A7A090`
were executed offline and compared with 7300's `AFB054` and `AF9D58`.
All 67 input vectors, including blue/white field-1 actions and a captured
field-7 copy action, produce **identical destination addresses and CAN data**.
The old run executed 133,382 instructions/stubs. Delphi runtime/buffer helpers,
the device accessor, raw transmit/receive boundaries and `0F 00` acknowledgements
were explicit stubs; these were not new hardware tests.

The legacy monitor setter at `A7CAEC` also matches the newer setter's normalized
executable spans, switch byte map and relative switch targets. Embedded jump
tables were compared as data rather than disassembled as instructions.
The masked monitor writer at `A7CF48` remains the corresponding stub.
These compared paths supply no additional direct panel RGB command candidate.

Evidence and reproducible offline checks:

- `archive/6466/comparison-hashes.json`
- `archive/6466/rgb-serializer-matching.json`
- `archive/6466/u027-rgb-emulation.json`
- `archive/6466/legacy-function-comparison.json`
- `archive/6466/code-comparison.json`
- `archive/6466/comparison-summary.json`

All paths above are relative to `/tmp/ampio-mdot15-led-20261206/`.
The two harnesses are `archive/6466/emulate_u027_rgb_6466.py` and
`archive/6466/emulate_legacy_function_6466.py`, run with the existing research
virtual environment. No CAN/MQTT connection, panel change, firmware update,
commit, push or release was made during this comparison. Historical version
3.5 has not been compared; the result applies specifically to the supplied
6466 build and the inspected paths.
