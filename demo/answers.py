"""Scripted answers for the demo recordings (the GIFs in the README). They are written by hand,
checked for facts, and streamed by mock providers: the demos show the interface and the hand-off,
not the quality of any particular model."""

YAGI_Q = "How does a Yagi antenna get its gain? Give me starting dimensions for 2.4 GHz."

YAGI = """A Yagi–Uda antenna gets its gain from **one powered element and several unpowered ones** that re-radiate. Only the driven element is connected to the feed line; the others pick up its field and send it out again with a phase shift that depends on their length and spacing.

### Why it is directional

- The **reflector** is slightly longer than half a wavelength, so it behaves inductively. Its re-radiated field cancels the signal behind the antenna.
- The **directors** are slightly shorter, so they behave capacitively. Each one adds in phase in the forward direction and pulls the beam tighter.
- More directors mean a narrower beam and more gain, but every extra director adds less than the one before it.

### Starting dimensions for 2.44 GHz

At 2.44 GHz, the free-space wavelength is λ = c / f ≈ **122.9 mm**. Typical starting values for a 6-element design:

| Element | Length | Position on the boom |
|---|---|---|
| Reflector | 0.50 λ ≈ 61 mm | 0 mm |
| Driven dipole | 0.47 λ ≈ 58 mm | 25 mm |
| Director 1 | 0.44 λ ≈ 54 mm | 40 mm |
| Director 2 | 0.43 λ ≈ 53 mm | 70 mm |
| Director 3 | 0.43 λ ≈ 53 mm | 105 mm |
| Director 4 | 0.42 λ ≈ 52 mm | 145 mm |

Expect roughly **9–10 dBi** from a design like this once it is tuned. Element diameter and a metal boom both shift the resonance, so treat the table as a starting point and tune in a simulator such as 4NEC2 or openEMS before you cut metal.

### Quick calculator

```python
c = 299_792_458
f = 2.44e9
lam = c / f * 1000          # mm
for name, k in [("reflector", 0.50), ("driven", 0.47), ("director", 0.43)]:
    print(f"{name:9s} {k * lam:6.1f} mm")
```

If you tell me the boom material and the element diameter, I can adjust the lengths for them."""

LIFI_Q = "What is IEEE 802.11bb, and where does Li-Fi standardisation stand now?"

LIFI_SOURCES = [
    {"title": "IEEE 802.11bb", "url": "https://en.wikipedia.org/wiki/IEEE_802.11bb"},
    {"title": "IEEE 802.11bb-2023 — Amendment 6: Light Communications", "url": "https://ieeexplore.ieee.org/document/10315104"},
    {"title": "New IEEE 802.11bb standard to significantly boost LiFi market", "url": "https://techblog.comsoc.org/2023/07/13/new-ieee-802-11bb-standard-to-significantly-boost-lifi-market/"},
    {"title": "LiFi spec OK'd as Wi-Fi complement", "url": "https://www.theregister.com/2023/07/14/lifi_spec_ieee_802_11bb_approved/"},
    {"title": "IEEE releases LiFi standard", "url": "https://www.fierce-network.com/tech/ieee-standardization-shines-spotlight-lifi"},
]

LIFI = """## What 802.11bb is

IEEE 802.11bb is an amendment to the Wi-Fi family that lets 802.11 networking run over light instead of radio [1][2]. It changes the physical layers and the MAC so that a light link looks to the rest of the system like another 802.11 band [2][4].

## The technical envelope

- **Band:** near-infrared light between 800 and 1000 nm, so the link is invisible to people [1][4].
- **Rates:** from 10 Mbit/s up to 9.6 Gbit/s at the MAC service access point, with interoperability between devices of different capability [1][4].
- **Light sources:** the amendment is written for solid-state emitters with different modulation bandwidths [2].

## How it got here

The Light Communications task group was formed in 2018, chaired by pureLiFi and supported by Fraunhofer HHI [5]. Ratification was concluded in June 2023 [3][5], and the standard was published by IEEE later that year as 802.11bb-2023, Amendment 6 [2].

## Where it stands now

The sources describe 802.11bb as the framework that should let products from different vendors work together, and pureLiFi already sells modules it calls standards-compliant [3][5]. They do not give deployment numbers, so how widely it is used today is not something these sources can answer.

One older alternative also exists: ITU-T G.9991, a line-of-sight optical networking standard approved in 2019 [1]."""

BATON_Q = "In short: what happens when a model runs out halfway through an answer?"

BATON = """Nothing you can see, apart from a small dot where it happened.

1. The board notices **why** the stream ended: quota used up, output limit, rate limit or a dropped connection.
2. It sends the next model in your list the conversation **plus the unfinished answer**, and asks it to repeat the last few words and carry on.
3. The first characters of the reply are held back for a moment. The stitcher removes the repeated words and any "Sure, continuing:" so the sentence joins cleanly.
4. The new model's text streams on from the exact word where the last one stopped.

If a model can continue an assistant turn natively (Claude can), step 2 is even simpler: it just receives the half-written reply and keeps writing it."""
