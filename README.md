# Frame Cinema (fork)

A VR cinema for Steam Frame. Watch Netflix, HBO Max, Disney+, Prime Video,
YouTube, or your Plex or Jellyfin library on a big screen in one of 15 rooms.

This is a fork of [Frame Cinema](https://github.com/sframelab/frame-cinema) by
Frame Lab, based on version 0.5.21. Frame Lab made the app; please don't report
problems with this version to them.

**There is no installer for this fork yet.** The downloads on upstream's Releases
page and itch.io are the original app, without the changes below.

## What this fork adds

### Services

- **YouTube**, in its own browser profile. Chrome installs uBlock Origin Lite in
  that profile from the Chrome Web Store.
- **Jellyfin**, by [Aritz Lopez](https://github.com/cubedtear/frame-cinema). Type
  your server's address once; `http://` servers on a home network work too.
- **4K output with hardware video decoding** for YouTube and Jellyfin, if you
  build and install your own Chromium with V4L2 support. It isn't included.
  Without it, both services use Chrome at 1080p.

### Rooms

Ten new rooms, with a paged room menu:

| Room | Setting |
|---|---|
| Screening Room | Indoor movie theatre with seats, curtains and lamps |
| Open-Air Cinema | Lawn, deck chairs and trees under a night sky |
| Engawa Garden | Japanese veranda facing a gravel garden |
| Lighthouse | Lighthouse interior above the sea |
| Snow Porch | Wooden deck in the snow, with mountains |
| Still Lake | Pier on a lake at night |
| Namaqualand Night | The Desert's cliffs, relit for night |
| Qwantani, Rogland and Kloppenheim Night | Three open landscapes from night-sky photography |

| Screening Room | Engawa Garden | Lighthouse |
|---|---|---|
| ![Screening Room](app/environments/screening_room-thumb.png) | ![Engawa Garden](app/environments/engawa_garden-thumb.png) | ![Lighthouse](app/environments/lighthouse-thumb.png) |

Coast and Desert have higher-resolution skies. Only the current room is kept in
memory, where the original loads every room at startup.

### Picture

- **Refresh rate matched to the video**, so 24, 30 and 60 fps play at an even
  cadence when the headset offers a suitable rate.
- **Eye-tracked foveated rendering**, on by default and switchable in **More**. It
  needs a Godot build with
  [godot#124811](https://github.com/godotengine/godot/pull/124811).
- **Sharper scenes**: the target is 2700 pixels wide per eye instead of 2160.
- **Adaptive resolution** now runs. The original has the code but never calls it.

![Observation Deck, with a sunrise photo on the screen](docs/images/observation-deck.jpg)

The app runs on the headset. Chrome plays the video, and Godot draws the room
around it. Each service has a separate browser profile, so your sign-ins stay
on the headset between sessions.

| Moon | Coast | Desert |
|---|---|---|
| ![Moon](docs/images/moon.jpg) | ![Coast](docs/images/coast.jpg) | ![Desert](docs/images/desert.jpg) |

![The service library](docs/images/library.jpg)

These images are renders from the app.

It runs on SteamOS ARM64, at 72 Hz unless a video calls for another rate. Picture quality
depends on the service, your subscription and what the service offers in a Linux
browser. Frame Cinema is independent and isn't affiliated with Valve or the
streaming services.

## Build and contribute

You can't build the full fork from this repository alone yet. Git holds the code,
room generators and build tools. Large files live outside it, and these aren't
published yet:

- the baked textures and meshes for the ten new rooms
- the larger Coast and Desert skies
- the patched Godot binary

The remaining assets come from upstream's 0.5.21 installer. The script reports the
files that differ:

```sh
git clone https://github.com/zampierilucas/frame-cinema.git
cd frame-cinema
python3 tools/fetch_assets.py FrameCinema-0.5.21-installer.sh
```

The new rooms' generators are in `rooms/<name>/`. See
[Getting started](release/GETTING-STARTED.md) for controls and
[Privacy](release/PRIVACY.md) for what the app stores.

- [Build and install](docs/build-and-install.md)
- [Rooms and how to add one](docs/rooms.md)
- [Architecture](docs/architecture.md)
- [Contributing](CONTRIBUTING.md)

## Repository layout

| Folder | Contents |
|---|---|
| `app/` | Godot project, launcher, browser bridge and most native helper sources |
| `release/` | Packager, installer, tests, user guides, licenses and Steam artwork |
| `rooms/observation-deck/` | Cabin generator, light baking, Earth and sky tools, preview renderer |
| `rooms/coast/tools/` | Coast floor geometry and lighting tools |
| `rooms/<name>/` | Generators and packing tools for the new rooms |
| `native/` | Pose and water reflection extensions |
| `tools/` | Asset fetching and build scripts |
| `docs/` | Developer guides |

## License and credits

Frame Cinema is by Frame Lab, with changes by the contributors to this fork. Its
own code is released under the MIT license; see [LICENSE](LICENSE). Third-party parts keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Frame Cinema's own images (the icon, room pictures and screenshots) are under
the same license, except the pictures of the Observation Deck's sky.

The outdoor rooms use Poly Haven CC0 scans. The Earth and sky use NASA imagery,
ESA Gaia data and the Yale Bright Star Catalogue. The Milky Way files, the
pictures that show them and the 2D-to-3D mode are for non-commercial use only.
[Third-party notices](THIRD_PARTY_NOTICES.md) lists each file with its source
and terms.

Steam and Steam Frame are trademarks of Valve Corporation. Streaming-service
names belong to their respective owners.
