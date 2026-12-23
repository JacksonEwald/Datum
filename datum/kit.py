"""The parts in my ELEGOO ESP32 kit, as the holes and openings a printed part needs.

All in mm, from the middle of each part, with its long side left to right. Every
size starts from the common datasheet or listing drawing. Kit modules differ from
those, so each part says it isn't checked until I've measured my own with calipers.

Openings already have a little room added, so the part slides in. Screw holes are
sized for the screw that fits the board's own hole (ISO 273, normal fit).
"""

from dataclasses import dataclass

from datum import hardware


@dataclass(frozen=True)
class Cut:
    """One hole, opening or pocket."""

    shape: str  # "circle", "rect" or "slot"
    x: float
    y: float
    width: float  # a circle's diameter, a slot's length
    height: float = 0.0  # a rectangle's or slot's other size
    hole: bool = False  # a screw or pin hole; otherwise an opening
    depth: float = 0.0  # a pocket this deep; 0 means as far as the step reaches


@dataclass(frozen=True)
class KitPart:
    title: str
    board: tuple[float, float]  # its outline, shown while it's chosen
    cuts: tuple[Cut, ...]
    note: str = ""  # anything to know before using it
    checked: bool = False  # measured on my real part


def _hole(x, y, size) -> Cut:
    return Cut("circle", x, y, size, hole=True)


def _round(x, y, size) -> Cut:
    return Cut("circle", x, y, size)


def _box(x, y, width, height, depth=0.0) -> Cut:
    return Cut("rect", x, y, width, height, depth=depth)


def _four(x, y, size) -> tuple[Cut, ...]:
    """Screw holes at the four corners of an x by y rectangle."""
    return tuple(_hole(a * x / 2, b * y / 2, size) for a in (-1, 1) for b in (-1, 1))


M2 = hardware.clearance("M2", "normal")  # for 2 mm board holes
M25 = hardware.clearance("M2.5", "normal")  # for 3 mm board holes
M3 = hardware.clearance("M3", "normal")
PILOT = 1.7  # for the small self-tapping screws that come with servos and sensors

PARTS = {
    # Boards and modules
    "esp32-board": KitPart(
        "ESP32 dev board", (55.0, 28.5),
        (_box(0, 0, 55.6, 29.1, depth=2.0),),
        "A cradle it sits in. Most ESP32 boards have no screw holes, and their size varies.",
    ),
    "esp32-usb": KitPart(
        "ESP32 USB-C port", (12.0, 6.5),
        (Cut("slot", 0, 0, 12.6, 7.0),),
        "Big enough for the cable's plug, for the wall next to the port.",
    ),
    "oled": KitPart(
        "0.96 inch OLED display", (27.3, 27.8),
        (*_four(23.4, 23.8, M2), _box(0, 0.5, 23.0, 12.6)),
        "The window shows the lit part of the screen. Pins along the top.",
    ),
    "gy-6500": KitPart(
        "GY-6500 motion sensor", (25.5, 15.5),
        (_hole(-10.0, 4.5, M25), _hole(10.0, 4.5, M25)),
    ),
    "power-module": KitPart(
        "Power supply module, jack and USB end", (33.0, 12.0),
        (_box(-8.0, 1.0, 9.6, 11.6), _box(8.0, -1.5, 13.6, 6.6)),
        "For the wall at its jack end: barrel jack on the left, USB on the right.",
    ),
    "uln2003": KitPart(
        "ULN2003 stepper driver", (35.0, 32.0), _four(29.5, 26.5, M25),
    ),
    "rc522": KitPart(
        "RC522 RFID reader", (60.0, 39.0), _four(52.0, 33.0, M25),
        "Cards read through about 3 mm of plastic, so it needs no opening.",
    ),
    "relay": KitPart(
        "5V relay module", (50.0, 26.0), _four(44.5, 20.5, M25),
    ),
    "dip-16": KitPart(
        "L293D or 74HC595 chip (16 pins)", (20.3, 7.6),
        tuple(_hole((n - 3.5) * 2.54, y, 1.0) for n in range(8) for y in (-3.81, 3.81)),
        "Pin holes 2.54 mm apart in two rows 7.62 mm apart, as on perfboard.",
    ),
    # Motors
    "28byj-48": KitPart(
        "28BYJ-48 stepper", (42.0, 28.0),
        (_hole(-17.5, 0, M3), _hole(17.5, 0, M3), _round(0, 8.0, 9.6)),
        "Its shaft is 8 mm off the middle of the motor, towards the top.",
    ),
    "sg90": KitPart(
        "SG90 servo", (32.2, 12.2),
        (_box(0, 0, 23.2, 12.6), _hole(-13.9, 0, PILOT), _hole(13.9, 0, PILOT)),
        "The body goes through and the tabs sit on the face, held by its own screws.",
    ),
    "dc-motor": KitPart(
        "DC motor (130 size)", (25.0, 20.0),
        (_round(0, 0, 6.6),),
        "An opening for the shaft's boss. It has no screw holes, so hold it with a clamp.",
    ),
    "fan-room": KitPart(
        "Fan blade room", (75.0, 75.0),
        (_round(0, 0, 81.0),),
        "Room for the DC motor's fan to spin.",
    ),
    # Sensors and inputs
    "ultrasonic": KitPart(
        "Ultrasonic distance sensor", (45.0, 20.0),
        (_round(-13.0, 0, 16.5), _round(13.0, 0, 16.5), *_four(42.0, 17.0, PILOT)),
    ),
    "pir": KitPart(
        "HC-SR501 PIR sensor", (32.3, 24.3),
        (_round(0, 0, 23.4), _hole(-14.0, 0, M2), _hole(14.0, 0, M2)),
        "Its two adjusting knobs are on the back, next to the pins.",
    ),
    "dht11": KitPart(
        "DHT11 temperature and humidity sensor", (28.5, 12.5),
        (_box(-5.0, 0, 16.0, 12.5), _hole(10.5, 0, M25)),
        "The blue sensor pokes through, so it feels the air outside.",
    ),
    "ir-receiver": KitPart(
        "IR receiver", (6.0, 6.0), (_round(0, 0, 6.0),),
    ),
    "joystick": KitPart(
        "Joystick module", (34.0, 26.0),
        (_round(0, 0, 21.0), *_four(26.67, 20.32, M3)),
        "Room for the stick to tilt under its cap.",
    ),
    "keypad": KitPart(
        "Membrane keypad (4 × 4)", (69.0, 77.0),
        (_box(0, 0, 70.0, 78.0, depth=1.0), _box(0, -37.5, 21.0, 3.0)),
        "A shallow pocket it sticks into, and a slot for its ribbon cable at the bottom.",
    ),
    "button-6": KitPart(
        "Push button (6 × 6 mm)", (6.0, 6.0), (_round(0, 0, 4.0),),
        "An opening for the plunger.",
    ),
    "button-12": KitPart(
        "Push button (12 × 12 mm, with cap)", (12.0, 12.0), (_round(0, 0, 12.2),),
    ),
    "pot": KitPart(
        "10K potentiometer", (10.0, 12.0), (_round(0, 0, 7.0),),
        "An opening for its shaft.",
    ),
    "photoresistor": KitPart("Photoresistor", (5.0, 5.0), (_round(0, 0, 5.3),)),
    "thermistor": KitPart("Thermistor", (4.0, 4.0), (_round(0, 0, 4.0),)),
    "tilt-switch": KitPart("Tilt switch", (6.0, 6.0), (_round(0, 0, 6.2),)),
    # Displays and outputs
    "7seg-1": KitPart(
        "7-segment display, one digit", (12.7, 19.0), (_box(0, 0, 12.9, 19.3),),
    ),
    "7seg-4": KitPart(
        "7-segment display, four digits", (50.4, 19.0), (_box(0, 0, 50.6, 19.3),),
    ),
    "led": KitPart(
        "LED (5 mm)", (5.0, 5.0), (_round(0, 0, 5.0),),
        "A press fit: the LED's rim stops it going through.",
    ),
    "rgb-led": KitPart(
        "RGB LED (5 mm)", (5.0, 5.0), (_round(0, 0, 5.0),),
        "A press fit: the LED's rim stops it going through.",
    ),
    "buzzer": KitPart(
        "Buzzer (active or passive, 12 mm)", (12.0, 12.0),
        (_round(0, 0, 1.6), *(_round(x, y, 1.6) for x, y in (
            (3.5, 0), (-3.5, 0), (1.75, 3.03), (-1.75, 3.03), (1.75, -3.03), (-1.75, -3.03)))),
        "Sound holes, for a buzzer behind the face.",
    ),
    # Other
    "breadboard-830": KitPart(
        "Breadboard (830 holes)", (165.1, 54.6), (_box(0, 0, 165.6, 55.1, depth=4.0),),
        "A tray it sits in.",
    ),
    "breadboard-400": KitPart(
        "Breadboard (400 holes)", (82.5, 54.6), (_box(0, 0, 83.0, 55.1, depth=4.0),),
        "A tray it sits in.",
    ),
}


def cuts(name, which="both") -> tuple[Cut, ...]:
    """The part's cuts: "both", or just the "holes" or the "openings"."""
    found = PARTS[name].cuts
    if which == "holes":
        return tuple(c for c in found if c.hole)
    if which == "openings":
        return tuple(c for c in found if not c.hole)
    return found
