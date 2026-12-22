#!/usr/bin/env python3
"""Walk through a running InkScriptio instance from the first sign-in, check
that each step works and take the screenshots used in the manual.

The walkthrough is meant for a fresh instance and a user without any data, so
the "-empty" screenshots really show the first run. It then uploads a recording,
waits for the transcription, edits it, tags it, generates a summary, exports
it, creates an automation and visits every page the manual describes. With
--admin-user it also captures the Django admin pages for the administration
part, in the language given by --lang; --only-admin skips the user walkthrough
and takes just those, --only-automations takes just the automation screenshots,
--only-sharing just the sharing ones.

Usage:
    pip install playwright && playwright install chromium
    python scripts/manual_walkthrough.py --url http://127.0.0.1:8000 \
        --user jana --password ... --lang cs --audio porada.mp3

Screenshots go to user_manual/docs/assets/screenshots/ as <name>.png for
Czech and <name>.en.png for English (the manual picks the localized file).
Run it once per language, each time with a user that has no data yet.
The exit code is 1 when a check fails; the report is printed and saved as
walkthrough-<lang>.json next to the screenshots (not committed).

Automations must be switched on in Site Settings (Automations enabled) for the
automation screenshots; pass --skip-automations where they are off. To retake
only those screenshots, without uploading a recording:
    python scripts/manual_walkthrough.py --url ... --user jana --password ... \
        --lang cs --only-automations

Sharing must be switched on in Site Settings (and the accounts must be in one
organization) for the sharing screenshots; they are taken when a colleague's
account is given, with the newest transcription of the user:
    python scripts/manual_walkthrough.py --url ... --user jana --password ... \
        --lang cs --only-sharing --colleague-email petr@example.com \
        --colleague-user petr --colleague-password ...
With --admin-user the sharing groups and the transfer of ownership page of the
administration are captured too.
"""
import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO / "user_manual" / "docs" / "assets" / "screenshots"
VIEWPORT = {"width": 1280, "height": 800}


class Walkthrough:
    def __init__(self, args):
        self.args = args
        self.base = args.url.rstrip("/")
        self.lang = args.lang
        self.out = Path(args.out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.results = []
        self.detail_url = None

    # -- helpers ----------------------------------------------------------

    def url(self, path):
        return f"{self.base}/{self.lang}/{path.lstrip('/')}"

    def shot(self, page, name, full_page=False):
        suffix = "" if self.lang == "cs" else f".{self.lang}"
        target = self.out / f"{name}{suffix}.png"
        page.screenshot(path=str(target), full_page=full_page)
        print(f"       screenshot {target.name}")

    def shot_tab(self, page, tab, name):
        """Open a tab of the transcription detail and capture it from the tab bar down."""
        page.goto(self.detail_url)
        self.settle(page)
        page.click(tab)
        page.wait_for_timeout(800)
        # Clip the full-page image instead of scrolling: the page scrolls back on its own.
        top = page.evaluate(
            "selector => document.querySelector(selector).getBoundingClientRect().top + window.scrollY", tab)
        height = page.evaluate("document.documentElement.scrollHeight")
        y = max(0, min(top - 24, height - VIEWPORT["height"]))
        suffix = "" if self.lang == "cs" else f".{self.lang}"
        target = self.out / f"{name}{suffix}.png"
        page.screenshot(path=str(target), full_page=True,
                        clip={"x": 0, "y": y, "width": VIEWPORT["width"], "height": min(VIEWPORT["height"], height - y)})
        print(f"       screenshot {target.name}")

    def settle(self, page, ms=500):
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except PlaywrightTimeout:
            pass
        page.wait_for_timeout(ms)

    def step(self, name, func, *func_args):
        started = time.time()
        try:
            detail = func(*func_args)
            ok = True
        except Exception as exc:  # a failed step must not stop the walkthrough
            detail = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"
            ok = False
        seconds = round(time.time() - started, 1)
        self.results.append({"step": name, "ok": ok, "detail": detail or "", "seconds": seconds})
        print(("PASS " if ok else "FAIL ") + f"{name} ({seconds}s)" + (f" | {detail}" if detail else ""))
        return ok

    def visit(self, page, path, name=None, expect=None):
        response = page.goto(self.url(path))
        self.settle(page)
        if response.status != 200:
            raise AssertionError(f"{path} returned {response.status}")
        if expect and page.locator(expect).count() == 0:
            raise AssertionError(f"{path}: {expect} not found")
        if name:
            self.shot(page, name)
        return page.url

    # -- user steps -------------------------------------------------------

    def login(self, page, user, password):
        page.goto(self.url("accounts/login/"))
        self.settle(page)
        page.fill("#id_username", user)
        page.fill("#id_password", password)
        page.click("button[type='submit']")
        self.settle(page)
        if "/login" in page.url:
            raise AssertionError("still on the sign-in page")
        html_lang = page.get_attribute("html", "lang")
        if html_lang != self.lang:
            raise AssertionError(f"interface language is {html_lang}, expected {self.lang}")
        return page.url

    def first_run_pages(self, page):
        self.shot_login_page(page)
        self.visit(page, "", "dashboard-empty")
        self.visit(page, "upload/", "upload-empty", "#id_file")
        page.click("#tab-url")
        page.wait_for_timeout(300)
        self.shot(page, "upload-url-tab-empty")
        self.visit(page, "transcriptions/", "transcription-list-empty")
        self.visit(page, "files/", "files-empty")
        self.visit(page, "record/", "record-empty")
        self.visit(page, "settings/", "settings-empty")
        self.visit(page, "templates/", "summary-templates-empty")
        return "8 pages"

    def shot_login_page(self, page):
        # The sign-in page needs a signed-out browser.
        context = page.context.browser.new_context(viewport=VIEWPORT, device_scale_factor=2, locale=self.args.locale)
        anonymous = context.new_page()
        anonymous.goto(self.url("accounts/login/"))
        self.settle(anonymous)
        self.shot(anonymous, "login")
        context.close()

    def upload(self, page):
        self.visit(page, "upload/", expect="#id_file")
        page.set_input_files("#id_file", self.args.audio)
        page.select_option("#id_language", self.args.audio_lang)
        if self.args.model:
            page.select_option("#id_whisper_model", self.args.model)
        if self.args.tags:
            # the hidden "tags" field is filled from the visible text input before it
            field = page.locator("xpath=//input[@name='tags']/preceding::input[@type='text'][1]")
            for tag in self.args.tags.split(","):
                field.type(tag.strip())
                field.press("Enter")
        page.evaluate("window.scrollTo(0, 0)")
        self.settle(page, 300)
        self.shot(page, "upload")
        page.click("#upload-form button[type='submit']")
        page.wait_for_url("**/transcriptions/**", timeout=60000)
        self.settle(page)
        self.detail_url = page.url.split("?")[0]
        self.shot(page, "transcription-processing")
        return self.detail_url

    def queue_pages(self, page):
        # Taken while the job is still in the queue or running.
        self.visit(page, "", "dashboard-queues")
        self.visit(page, "upload/", "upload-queue-banner")
        return "dashboard and upload while a job is running"

    def wait_completed(self, page):
        deadline = time.time() + self.args.transcribe_timeout
        while time.time() < deadline:
            page.goto(self.detail_url)
            self.settle(page, 300)
            if page.locator("#tab-segments").count():
                return f"completed after {int(self.args.transcribe_timeout - (deadline - time.time()))}s"
            body = page.inner_text("body")
            if "Traceback" in body:
                raise AssertionError("error page")
            page.wait_for_timeout(4000)
        raise AssertionError(f"not completed within {self.args.transcribe_timeout}s")

    def detail(self, page):
        page.goto(self.detail_url)
        self.settle(page, 1500)
        text = page.inner_text("#transcription-text") if page.locator("#transcription-text").count() else ""
        self.shot(page, "transcription-detail")
        self.shot_tab(page, "#tab-segments", "transcription-segments")
        segments = page.locator("#segments-container .segment").count()
        if segments == 0:
            raise AssertionError("no segments")
        expected = self.args.expect_word
        if expected and expected.lower() not in (text or page.inner_text("body")).lower():
            raise AssertionError(f"expected word '{expected}' not in the transcript")
        return f"{segments} segments"

    def flag_segment(self, page):
        page.goto(self.detail_url)
        self.settle(page)
        page.click("#tab-segments")
        page.wait_for_timeout(400)
        button = page.locator("#segments-container button[hx-post*='toggle-flag']").first
        with page.expect_response(lambda r: "toggle-flag" in r.url) as info:
            button.click()
        if info.value.status != 200:
            raise AssertionError(f"toggle-flag returned {info.value.status}")
        page.goto(self.detail_url + "?flagged=1")
        self.settle(page)
        page.click("#tab-segments")
        page.wait_for_timeout(400)
        shown = page.locator("#segments-container .segment").count()
        if shown != 1:
            raise AssertionError(f"flagged-only view shows {shown} segments, expected 1")
        return "flag saved, flagged-only view shows 1 segment"

    def _open_editor(self, page):
        page.goto(self.detail_url + "edit/")
        self.settle(page)
        row = page.locator(".segment").first
        row.locator(".segment-text").click()
        return row.locator(".segment-editor")

    def _save_editor(self, page, editor, text):
        editor.locator("textarea").fill(text)
        with page.expect_response(lambda r: "/save/" in r.url) as info:
            editor.locator("button").first.click()
        if info.value.status != 200:
            raise AssertionError(f"save returned {info.value.status}")

    def edit_segment(self, page):
        editor = self._open_editor(page)
        original = editor.locator("textarea").input_value()
        self._save_editor(page, editor, original.rstrip() + " [OK]")
        page.goto(self.detail_url)
        self.settle(page)
        if "[OK]" not in page.inner_text("body"):
            raise AssertionError("edited text not shown on the detail page")
        # put the original text back so the screenshots stay clean
        editor = self._open_editor(page)
        self.shot(page, "transcription-edit")
        self._save_editor(page, editor, original)
        return "segment text saved and restored"

    def add_tag(self, page):
        page.goto(self.detail_url)
        self.settle(page)
        section = page.locator("#tag-section")
        field = page.locator("#tag-input")
        field.fill(self.args.extra_tag)
        with page.expect_response(lambda r: "add-tag" in r.url) as info:
            field.press("Enter")
        if info.value.status != 200:
            raise AssertionError(f"add-tag returned {info.value.status}")
        page.wait_for_timeout(500)
        if self.args.extra_tag not in section.inner_text():
            raise AssertionError("tag not shown")
        return f"tag '{self.args.extra_tag}' added"

    def exports(self, page):
        statuses = {}
        for fmt in ("txt", "pdf", "docx"):
            response = page.request.get(f"{self.detail_url}export/{fmt}/")
            statuses[fmt] = f"{response.status}/{len(response.body())}B"
            if response.status != 200 or len(response.body()) < 100:
                raise AssertionError(f"export {fmt}: {statuses[fmt]}")
        return ", ".join(f"{k} {v}" for k, v in statuses.items())

    def summary(self, page):
        page.goto(self.detail_url)
        self.settle(page)
        # The form lives in the side panel; the summary tab only exists once a
        # summary is finished, and the page reloads by itself when it is.
        if page.locator("#generate-summary-btn").count() == 0:
            raise AssertionError("summary form not available (no AI model configured?)")
        select = page.locator("#summary-template")
        options = select.locator("option").evaluate_all("els => els.filter(e => e.value).map(e => e.value)")
        select.select_option(options[0])
        page.click("#generate-summary-btn")
        deadline = time.time() + self.args.summary_timeout
        while time.time() < deadline:
            page.wait_for_timeout(5000)
            if page.locator("#tab-summary").count():
                break
        else:
            raise AssertionError(f"no summary within {self.args.summary_timeout}s")
        self.shot_tab(page, "#tab-summary", "transcription-summary")
        return f"summary generated in {int(self.args.summary_timeout - (deadline - time.time()))}s"

    def populated_pages(self, page):
        self.visit(page, "", "dashboard")
        self.visit(page, "transcriptions/", "transcription-list")
        self.visit(page, "files/", "files")
        self.visit(page, "upload/", expect="#id_file")
        page.click("#tab-url")
        page.wait_for_timeout(300)
        self.shot(page, "upload-url-tab")
        self.visit(page, "record/", "record")
        self.visit(page, "settings/", "settings")
        page.screenshot(path=str(self.out / ("settings-full" + ("" if self.lang == "cs" else f".{self.lang}") + ".png")),
                        full_page=True)
        self.visit(page, "templates/", "summary-templates")
        return "7 pages"

    def automations(self, page):
        """Settings -> Automations: the empty list, the editor of a saved
        automation, and the list with it."""
        self.visit(page, "settings/automations/")
        if page.locator("a[href$='/settings/automations/new/']").count() == 0:
            raise AssertionError(
                "a new automation cannot be created (Automations enabled is off in Site Settings, "
                "or the user reached the limit); use --skip-automations")
        if page.locator(".automation-delete-form").count() == 0:
            self.shot(page, "automations-empty")
        self.visit(page, "settings/automations/new/", expect="#id_name")
        czech = self.lang == "cs"
        name = self.args.automation_name or ("Porady: souhrn e-mailem" if czech else "Meetings: summary by email")
        page.fill("#id_name", name)
        page.fill("#id_tags", self.args.automation_tags or ("porada" if czech else "meeting"))
        if page.locator("#id_steps_0_action_type").count() == 0:
            page.click("form button[type='button']:has(svg)")
            page.wait_for_timeout(300)
        page.select_option("#id_steps_0_action_type", "create_summary")
        templates = page.locator("#id_steps_0_summary_template option").evaluate_all(
            "els => els.filter(e => e.value).map(e => e.value)")
        if not templates:
            raise AssertionError("no summary template to choose from")
        page.select_option("#id_steps_0_summary_template", templates[0])
        # The email step is offered only when the administrator allowed the
        # email channel and the user has an address.
        steps = "summary"
        email_allowed = page.locator("#id_steps_0_action_type option[value='send_email']:not([disabled])").count()
        if email_allowed:
            page.click("form button[type='button']:has(svg)")
            page.wait_for_timeout(300)
            page.select_option("#id_steps_1_action_type", "send_email")
            steps = "summary and email"
        page.click("form.max-w-3xl button[type='submit']")
        page.wait_for_url("**/settings/automations/", timeout=15000)
        self.settle(page)
        link = page.locator("li a.font-display", has_text=name).first
        if link.count() == 0:
            raise AssertionError("the saved automation is not in the list")
        # The editor is captured after saving: only then do the headings of
        # the cards and the run history reflect what was entered.
        link.click()
        page.wait_for_selector("#id_name")
        self.settle(page)
        self.shot(page, "automation-edit", full_page=True)
        # A fresh visit, so the "saved" toast is not in the picture.
        self.visit(page, "settings/automations/", "automations")
        return f"automation '{name}' saved ({steps})"

    def sharing(self, page, browser):
        """The Share page of a transcription with a colleague, a group and the
        link (as far as the administrator allowed them), and what the
        colleague sees."""
        if not self.detail_url:
            self.visit(page, "transcriptions/")
            links = page.locator("a[href*='/transcriptions/']").evaluate_all(
                "els => els.map(e => e.href).filter(h => /\\/transcriptions\\/[0-9a-f-]{36}\\/$/.test(h))")
            if not links:
                raise AssertionError("no transcription to share")
            self.detail_url = links[0]
        page.goto(self.detail_url)
        self.settle(page)
        if page.locator("#share-link").count() == 0:
            raise AssertionError(
                "no Share button (Sharing enabled is off in Site Settings, the account has no "
                "organization, or the transcription is not completed); use --skip-sharing")
        page.click("#share-link")
        page.wait_for_selector("#share-form")
        self.settle(page)
        shares_url = page.url
        done = []
        if self.args.colleague_email not in page.inner_text("main"):
            page.fill("#share-email", self.args.colleague_email)
            page.click("#share-form button[type='submit']")
            self.settle(page)
            if self.args.colleague_email not in page.inner_text("main"):
                raise AssertionError("the colleague is not in the list after sharing")
        done.append("colleague")
        if page.locator("#group-form").count():
            groups = page.locator("#share-group option").evaluate_all(
                "els => els.filter(e => e.value).map(e => e.value)")
            if groups:
                page.select_option("#share-group", groups[0])
                page.click("#group-form button[type='submit']")
                self.settle(page)
                done.append("group")
        link_url = ""
        if page.locator("#new-link-role").count():
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#new-link-role").locator("xpath=ancestor::form").locator(
                "button[type='submit']").click()
            page.wait_for_selector("#link-url")
            link_url = page.input_value("#link-url")
            done.append("link")
        # A fresh visit: without the toast and without the address of the link,
        # which is shown only once and has no place in a manual.
        page.goto(shares_url)
        self.settle(page)
        self.shot(page, "sharing-page", full_page=True)

        context = browser.new_context(viewport=VIEWPORT, device_scale_factor=2, locale=self.args.locale)
        colleague = context.new_page()
        try:
            self.login(colleague, self.args.colleague_user, self.args.colleague_password)
            self.visit(colleague, "transcriptions/shared/", "shared-with-me")
            colleague.goto(self.detail_url)
            self.settle(colleague, 1000)
            if colleague.locator("#shared-by").count() == 0:
                raise AssertionError("the colleague does not see the shared transcription")
            self.shot(colleague, "shared-detail")
            if link_url:
                colleague.goto(link_url)
                self.settle(colleague)
                if not colleague.locator("#join-submit").is_enabled():
                    raise AssertionError("the page of the link does not offer to open it")
                self.shot(colleague, "sharing-join")
        finally:
            context.close()
        return "shared with: " + ", ".join(done)

    def manual(self, page):
        response = page.goto(f"{self.base}/manual/")
        self.settle(page)
        html_lang = page.get_attribute("html", "lang")
        if response.status != 200 or html_lang != self.lang:
            raise AssertionError(f"/manual/ -> {page.url} status {response.status} lang {html_lang}")
        return page.url

    # -- admin steps ------------------------------------------------------

    def admin_pages(self, browser):
        # The admin interface follows the language prefix of the URL.
        context = browser.new_context(viewport=VIEWPORT, device_scale_factor=2, locale=self.args.locale)
        page = context.new_page()
        page.goto(self.url("admin/login/"))
        page.fill("input[name='username']", self.args.admin_user)
        page.fill("input[name='password']", self.args.admin_password)
        page.click("button[type='submit'], input[type='submit']")
        self.settle(page)
        if "/login" in page.url:
            raise AssertionError("admin sign-in failed")
        pages = {
            "admin-home": "/admin/",
            "admin-site-settings": "/admin/core/sitesettings/1/change/",
            "admin-usage-report": "/admin/core/sitesettings/usage-report/",
            "admin-users": "/admin/auth/user/",
            "admin-audit-events": "/admin/accounts/auditevent/",
        }
        for name, path in pages.items():
            response = page.goto(self.url(path))
            self.settle(page, 800)
            if response.status != 200:
                raise AssertionError(f"{path} returned {response.status}")
            html_lang = page.get_attribute("html", "lang") or ""
            if not html_lang.startswith(self.lang):
                raise AssertionError(f"{path} is in '{html_lang}', expected '{self.lang}'")
            self.shot(page, name)
        page.goto(self.url(pages["admin-site-settings"]))
        self.settle(page, 2500)  # the diagnostics run on load
        self.shot(page, "admin-site-settings-full", full_page=True)
        context.close()
        return f"{len(pages)} admin pages"

    def admin_sharing_pages(self, browser):
        """Sharing groups and the confirmation page of a transfer of ownership
        (nothing is transferred: the page is left without confirming)."""
        context = browser.new_context(viewport=VIEWPORT, device_scale_factor=2, locale=self.args.locale)
        page = context.new_page()
        try:
            page.goto(self.url("admin/login/"))
            page.fill("input[name='username']", self.args.admin_user)
            page.fill("input[name='password']", self.args.admin_password)
            page.click("button[type='submit'], input[type='submit']")
            self.settle(page)
            if "/login" in page.url:
                raise AssertionError("admin sign-in failed")
            response = page.goto(self.url("/admin/core/sharegroup/"))
            self.settle(page, 800)
            if response.status != 200:
                raise AssertionError(f"sharing groups returned {response.status}")
            self.shot(page, "admin-sharing-groups")
            page.goto(self.url("/admin/core/transcription/"))
            self.settle(page, 800)
            if page.locator("input[name='_selected_action']").count() == 0:
                raise AssertionError("no transcription to select for the transfer page")
            page.locator("input[name='_selected_action']").first.check()
            page.select_option("select[name='action']", "transfer_ownership")
            page.click("button[name='index']")
            page.wait_for_selector("#id_new_owner")
            self.settle(page)
            self.shot(page, "admin-transfer-ownership")
        finally:
            context.close()
        return "sharing groups, transfer of ownership"

    # -- run --------------------------------------------------------------

    def run(self):
        args = self.args
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=not args.headed)
            if args.only_admin:
                self.step("admin pages", self.admin_pages, browser)
                browser.close()
                return self.finish()
            context = browser.new_context(viewport=VIEWPORT, device_scale_factor=2, locale=args.locale)
            page = context.new_page()
            if not self.step("sign in", self.login, page, args.user, args.password):
                browser.close()
                return self.finish()
            if args.only_automations:
                self.step("create an automation", self.automations, page)
                browser.close()
                return self.finish()
            if args.only_sharing:
                self.step("share a transcription", self.sharing, page, browser)
                if args.admin_user:
                    self.step("admin pages of sharing", self.admin_sharing_pages, browser)
                browser.close()
                return self.finish()
            if not args.skip_first_run:
                self.step("first run: empty pages", self.first_run_pages, page)
            if self.step("upload a recording", self.upload, page):
                self.step("pages while the job runs", self.queue_pages, page)
                if self.step("transcription completes", self.wait_completed, page):
                    self.step("transcription detail and segments", self.detail, page)
                    self.step("flag a segment and filter flagged", self.flag_segment, page)
                    self.step("edit a segment", self.edit_segment, page)
                    self.step("add a tag", self.add_tag, page)
                    self.step("export TXT, PDF, DOCX", self.exports, page)
                    if not args.skip_summary:
                        self.step("generate a summary", self.summary, page)
            if not args.skip_automations:
                self.step("create an automation", self.automations, page)
            if args.colleague_email and not args.skip_sharing:
                self.step("share a transcription", self.sharing, page, browser)
            self.step("pages with data", self.populated_pages, page)
            self.step("manual opens in the interface language", self.manual, page)
            if args.admin_user:
                self.step("admin pages", self.admin_pages, browser)
                if args.colleague_email and not args.skip_sharing:
                    self.step("admin pages of sharing", self.admin_sharing_pages, browser)
            browser.close()
        return self.finish()

    def finish(self):
        failed = [r for r in self.results if not r["ok"]]
        report = self.out / f"walkthrough-{self.lang}.json"
        report.write_text(json.dumps(self.results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n{len(self.results) - len(failed)} of {len(self.results)} steps passed; report: {report}")
        return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--user", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--lang", choices=["cs", "en"], default="cs", help="interface language")
    parser.add_argument("--audio", default="", help="recording to upload (not needed with --only-automations / --only-admin)")
    parser.add_argument("--audio-lang", default=None, help="language of the recording (default: --lang)")
    parser.add_argument("--model", default="", help="model value to select (default: the preselected one)")
    parser.add_argument("--tags", default="", help="comma-separated tags for the upload form")
    parser.add_argument("--extra-tag", default="walkthrough", help="tag added on the detail page")
    parser.add_argument("--expect-word", default="", help="word that must appear in the transcript")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--admin-user", default="")
    parser.add_argument("--admin-password", default="")
    parser.add_argument("--only-admin", action="store_true",
                        help="take only the admin screenshots (needs --admin-user)")
    parser.add_argument("--transcribe-timeout", type=int, default=600)
    parser.add_argument("--summary-timeout", type=int, default=600)
    parser.add_argument("--skip-first-run", action="store_true", help="user already has data")
    parser.add_argument("--skip-summary", action="store_true")
    parser.add_argument("--skip-automations", action="store_true", help="automations are off on this instance")
    parser.add_argument("--only-automations", action="store_true",
                        help="sign in and take only the automation screenshots")
    parser.add_argument("--automation-name", default="", help="name of the automation (default by language)")
    parser.add_argument("--automation-tags", default="", help="tag condition of the automation (default by language)")
    parser.add_argument("--colleague-email", default="",
                        help="address of a colleague's account to share with (takes the sharing screenshots)")
    parser.add_argument("--colleague-user", default="", help="the colleague's user name")
    parser.add_argument("--colleague-password", default="")
    parser.add_argument("--skip-sharing", action="store_true", help="sharing is off on this instance")
    parser.add_argument("--only-sharing", action="store_true",
                        help="sign in and take only the sharing screenshots (the user needs a transcription)")
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    if args.only_admin:
        if not args.admin_user:
            parser.error("--only-admin needs --admin-user and --admin-password")
    elif args.only_automations:
        if not (args.user and args.password):
            parser.error("--only-automations needs --user and --password")
    elif args.only_sharing:
        if not (args.user and args.password):
            parser.error("--only-sharing needs --user and --password")
    elif not (args.user and args.password and args.audio):
        parser.error("--user, --password and --audio are required")
    if (args.only_sharing or args.colleague_email) and not (
            args.colleague_email and args.colleague_user and args.colleague_password):
        parser.error("sharing needs --colleague-email, --colleague-user and --colleague-password")
    args.audio_lang = args.audio_lang or args.lang
    args.locale = "cs-CZ" if args.lang == "cs" else "en-GB"
    sys.exit(Walkthrough(args).run())


if __name__ == "__main__":
    main()
