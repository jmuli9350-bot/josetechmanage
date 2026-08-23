import os
import sys
import webbrowser


DEFAULT_APP_URL = "https://josetechmanage.vercel.app/"


def main():
    app_url = os.getenv("JOSETECH_APP_URL", DEFAULT_APP_URL).strip() or DEFAULT_APP_URL
    webbrowser.open(app_url, new=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())