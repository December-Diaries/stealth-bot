from camoucat.sync_api import Camoucat

with Camoucat(
    headless=False,
    humanize=True,
    os="windows",
    persistent_context=True,
    user_data_dir="./reddit_profile",
    i_know_what_im_doing=True,
) as browser:
    page = browser.pages[0] if browser.pages else browser.new_page()
    page.goto("https://old.reddit.com")

    # If stuck on the "Welcome back!" redirect page, click through it
    if "/login" in page.url and page.get_by_text("this link").count() > 0:
        page.get_by_text("this link").click()
        page.wait_for_load_state("domcontentloaded")

    print(page.title())

    if page.locator("form.logout").count() == 0:
        input("Log into Reddit in the browser window, then press ENTER here...")

    page.wait_for_timeout(3000)
    print("Logged in!")