# DjinnTemplate v1.2

Create your own apps for [Djinn Bin](https://github.com/Eastyeast/DjinnBin) using AI, or write them yourself.

**[Download DjinnTemplate (source ZIP)](https://github.com/Eastyeast/DjinnTemplate/archive/refs/heads/main.zip)**

## Quick start

1. Download the complete ZIP and give it to your AI along with a description of the app you want.
2. Ask the AI for a finished Enhanced `.djinn` app and a rule-by-rule test report.
3. Have it double-check or triple-check the finished app against **all 20 rules** it is able to test. AI makes mistakes, and a passing checker is not proof of full compliance.
4. Some rules cannot be fully tested by AI. Manually test the remaining behaviors in Djinn Bin, especially actual Windows/Linux behavior, navigation, file operations and background jobs.
5. Open Djinn Bin, choose **+ Add app**, and install your trusted `.djinn` file.

## Sessions

The starter uses the v1.2 session and temporary folders. Rule 16 covers crash recovery, normal exit, app overrides and permanent saves. Test a real launcher exit as well as page navigation. The startup checker only exercises page navigation.

## Categories and confirmations

Set `"category": "Games"` in a game's `info.json` to place it in the Games tab on [Djinn Bin v1.2](https://github.com/Eastyeast/DjinnBin). The starter is a text editor, so its category is Everyday. See the [category list and rules](DJINN_RULES.txt).

Clear, Reset, New game and New snip should work immediately. Preserve drafts and saved progress so a person can start over safely. Ask once before deleting files, overwriting saved work, losing unrecoverable edits or starting an optional download that needs consent. Reuse the confirmation in the file picker or installer when it already covers the action.

## What is included?

| File or folder | Purpose |
|---|---|
| [DJINN_RULES.txt](DJINN_RULES.txt) | All 20 rules for creating an app |
| [HOW TO MAKE AN APP.txt](HOW%20TO%20MAKE%20AN%20APP.txt) | Step-by-step development and testing instructions |
| [Template](Template/) | Working starter app and manifest |
| [Reference](Reference/) | Djinn Bin reference files; do not bundle them with apps |
| [THEME_API.txt](THEME_API.txt) | Supported theme widgets and options |
| [djinn_enhanced.py](djinn_enhanced.py) | Packer and integrity verification |
| [check_app.py](check_app.py) | Static checker and actual add-app validation |
| [startup_test.py](startup_test.py) | Optional startup test for trusted apps |

## Enhanced Djinn format

A `.djinn` is a versioned container holding an archive of source code, metadata and required notices. It includes a SHA-256 integrity digest to detect file corruption. It is not just a ZIP renamed to `.djinn`; legacy plain ZIP files are rejected. A valid hash is not a digital signature or proof that code is safe. Read the [format specification](ENHANCED_FORMAT.txt).

## Build and check an app yourself

Use Python 3.12 with Djinn Bin's core packages installed. From the extracted template directory:

```sh
python djinn_enhanced.py pack Template MyApp.djinn
python djinn_enhanced.py verify MyApp.djinn
python check_app.py MyApp.djinn
```

For a trusted app with its required packages and a working desktop display:

```sh
python check_app.py MyApp.djinn --startup
```

On Windows use the Python interpreter in Djinn Bin's `.djinn-runtime\Scripts\python.exe` if needed; on Linux use `.djinn-runtime/bin/python`. See the full instructions for paths and dependencies. Some apps need extra packages or a separate Python and pip installation. Follow Rule 14 and declare all requirements.

## License

The template and project-owned reference code are under the [MIT license](LICENSE). Apps you create may use a compatible license of your choice. Preserve applicable notices and do not package third-party runtimes, binaries, dependencies or model weights. See [licensing instructions](LICENSING.txt) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Related repositories

- [DjinnBin](https://github.com/Eastyeast/DjinnBin)
- [DjinnApps](https://github.com/Eastyeast/DjinnApps)
