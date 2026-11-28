# Telegram bot - colored inline buttons

A custom build of Home Assistant's built-in
[Telegram bot](https://www.home-assistant.io/integrations/telegram_bot) integration that adds the Telegram `style` option to inline keyboard buttons (`primary`, `success`, `danger`).

Every day a GitHub Action takes the official integration from the latest stable Home Assistant release, applies the patch in [`patches/`](patches/) and publishes a new release, so you can update from HACS.

> This overrides the built-in `telegram_bot` integration. Home Assistant will log a warning that a custom integration replaces a core one - that is expected. To go back, remove it from HACS and restart.

## Install (HACS)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?category=integration&repository=ha-telegram-bot-styles&owner=tzagim)

Click the button above, or add it manually:

1. HACS → ⋮ → **Custom repositories** → add
   `https://github.com/tzagim/ha-telegram-bot-styles`, type **Integration**.
2. Search for **Telegram bot (button styles)** → **Download**.
3. Restart Home Assistant. Your existing Telegram bot configuration keeps working.

HACS only offers a release whose minimum Home Assistant version matches yours, so update Home Assistant first, then the integration.

## Usage

Each button can now be a dict with `text`, `style`, and **one** of `callback_data` or `url`. The old formats still work and can be mixed in.

```yaml
action: telegram_bot.send_message
data:
  message: "Open the garage door?"
  inline_keyboard:
    - - text: "Yes"
        callback_data: /garage_open
        style: success
      - text: "No"
        callback_data: /garage_cancel
        style: danger
    - - text: "Camera"
        url: https://example.com/camera
        style: primary
```

## How it works

| Path | What it is |
|---|---|
| `scripts/build.py` | Downloads the official component from the Home Assistant wheel on PyPI, applies the patches, merges translations, sets the version |
| `patches/*.patch` | The code changes (unified diff against `bot.py`) |
| `overlay/translations/*.json` | Extra error messages, merged into `strings.json` and `translations/` |
| `custom_components/telegram_bot/` | **Generated** - do not edit by hand |
| `.github/workflows/build.yml` | Runs daily, on manual dispatch, and when patches change |

The version is `<HA version>.<patch version if needed>`, e.g. `2026.11.3.1`, so a new release is made when Home Assistant releases **or** when the patch changes.

If upstream changes so much that the patch no longer applies, the build stops, nothing is released, and an issue labelled `build-failed` is opened. To fix it, regenerate the patch against the new `bot.py` and push it.

Build locally:

```bash
python3 scripts/build.py                       # latest Home Assistant
python3 scripts/build.py --ha-version 2026.11.3
```

## License

The integration code comes from [Home Assistant Core](https://github.com/home-assistant/core)
and is licensed under the Apache License 2.0.
