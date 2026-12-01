"""Read public BambooHR career pages through a networkless browser."""

import os
import re
import socketserver
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
from threading import Thread, Timer
from time import monotonic
from urllib.parse import parse_qs, urlsplit, urlunsplit
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi import HTTPException as APIError
from pydantic import BaseModel, Field

from career_agent.career_pages import (
    AGENT,
    CareerPageError,
    CareerPageRateLimited,
    CareerPageReader,
    PinnedConnection,
    interrupt_read,
    public_address,
    public_url,
)

RENDER_SOCKET = "/public-relay/render.sock"
FETCH_SOCKET = "/public-relay/fetch.sock"
ASSETS = "staticfe.bamboohr.com"
BOARD = re.compile(r"/careers/?")
DETAIL = re.compile(r"/careers/([0-9]{1,16})/?")
COMPANY_PATHS = {"/careers/list", "/careers/company-info", "/ajax/get_currency"}
RENDER_TIMEOUT = 80
MAX_RESPONSE = 12 * 1024 * 1024


def bamboo_page(url):
    parts = urlsplit(public_url(url))
    if (not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.bamboohr\.com", parts.hostname)
            or parts.hostname == ASSETS or parts.query
            or not (BOARD.fullmatch(parts.path) or DETAIL.fullmatch(parts.path))):
        raise CareerPageError("Use a public BambooHR careers or posting URL")
    return parts


class PublicResources:
    def __init__(self, url):
        self.entry = bamboo_page(url)
        self.reader = CareerPageReader(url)
        self.cache = {}
        self.assets_address = None
        self.deadline = monotonic() + RENDER_TIMEOUT
        self.left = 48 * 1024 * 1024
        self.rate_limit = None

    def permits(self, parts, kind):
        if kind == "document":
            if parts.netloc != self.entry.netloc or parts.query:
                return False
            if BOARD.fullmatch(self.entry.path):
                return bool(BOARD.fullmatch(parts.path) or DETAIL.fullmatch(parts.path))
            return parts.path.rstrip("/") == self.entry.path.rstrip("/")
        if parts.netloc == self.entry.netloc:
            if parts.path in COMPANY_PATHS:
                return kind in {"xhr", "fetch"}
            if parts.path.endswith("/detail"):
                detail_page = parts._replace(path=parts.path[:-7], query="")
                return kind in {"xhr", "fetch"} and self.permits(detail_page, "document")
            return False
        return (parts.netloc == ASSETS and kind in {"script", "stylesheet", "fetch", "xhr"}
                and parts.path.endswith((".js", ".css", ".json")))

    def get(self, url, kind):
        url = public_url(url)
        parts = urlsplit(url)
        if self.rate_limit or not self.permits(parts, kind) or monotonic() >= self.deadline:
            return None
        if parts.netloc == self.reader.host:
            if not self.reader.allows(url):
                return None
            address = self.reader.address
        else:
            if self.assets_address is None:
                self.assets_address = public_address(ASSETS)
            address = self.assets_address
        if url in self.cache:
            return self.cache[url]
        if len(self.cache) >= 180 or self.left <= 0:
            return None
        result = self.fetch(parts, address, kind)
        self.cache[url] = result
        return result

    def fetch(self, parts, address, kind):
        target = urlunsplit(("", "", parts.path, parts.query, ""))
        connection = PinnedConnection(parts.netloc, address)
        timer = None
        try:
            connection.request("GET", target, headers={"User-Agent": AGENT})
            timer = Timer(6, interrupt_read, args=(connection.sock,))
            timer.daemon = True
            timer.start()
            with connection.getresponse() as response:
                if response.status == 429:
                    self.rate_limit = CareerPageRateLimited(response.getheader("Retry-After", ""))
                if response.status != 200 or self.rate_limit is not None:
                    return None
                limit = min(self.left, MAX_RESPONSE)
                content_type = response.getheader("Content-Type", "")
                if (kind == "document" and not content_type.startswith("text/html")
                        or response.getheader("Content-Encoding", "identity") != "identity"
                        or any(ord(char) < 32 or ord(char) > 126 for char in content_type)):
                    return None
                data = response.read(limit + 1)
                if len(data) <= limit:
                    self.left -= len(data)
                    return content_type, data
                return None
        except (OSError, HTTPException):
            return None
        finally:
            if timer is not None:
                timer.cancel()
            connection.close()


class FetchRequest(BaseHTTPRequestHandler):
    def address_string(self):
        return "local"

    def log_message(self, *_args):
        pass

    def do_GET(self):
        query = parse_qs(urlsplit(self.path).query, max_num_fields=3)
        token = query.get("token", [None])[0]
        scan = self.server.scan
        if not scan or token != scan[0]:
            self.send_error(403)
            return
        try:
            resource = scan[1].get(query.get("url", [""])[0], query.get("kind", [""])[0])
        except ValueError:
            resource = None
        if not resource:
            self.send_error(404)
            return
        content_type, data = resource
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass


@contextmanager
def rendered_browser():
    # Start a reverse relay in the discovery worker. Only this worker has internet access.
    if os.path.exists(FETCH_SOCKET):
        os.unlink(FETCH_SOCKET)
    with socketserver.UnixStreamServer(FETCH_SOCKET, FetchRequest) as server, httpx.Client(
        transport=httpx.HTTPTransport(uds=RENDER_SOCKET), base_url="http://browser",
        timeout=RENDER_TIMEOUT + 4, trust_env=False,
    ) as client:
        server.scan = None
        os.chmod(FETCH_SOCKET, 0o660)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def render(url, after):
            resources = PublicResources(url)
            if not resources.reader.allows(url):
                raise CareerPageError("Robots rules block this BambooHR careers page")
            token = uuid4().hex
            server.scan = token, resources
            try:
                response = client.post("/render", json={"url": url, "after": after, "token": token})
                if resources.rate_limit is not None:
                    raise resources.rate_limit
                response.raise_for_status()
                return response.json()
            except CareerPageRateLimited:
                raise
            except (httpx.HTTPError, ValueError):
                raise CareerPageError("The public BambooHR page could not be rendered") from None
            finally:
                server.scan = None

        try:
            yield render
        finally:
            server.shutdown()
            thread.join(timeout=3)
            os.unlink(FETCH_SOCKET)


class RenderJob(BaseModel):
    url: str = Field(max_length=2000)
    after: str | None = Field(default=None, pattern=r"^[0-9]{1,16}$")
    token: str = Field(pattern=r"^[a-f0-9]{32}$")


def render_board(browser, job, fetch):
    from playwright.sync_api import Error as BrowserError

    entry = bamboo_page(job.url)
    context = browser.new_context(service_workers="block", accept_downloads=False, user_agent=AGENT)
    deadline = monotonic() + 68

    def route_request(route):
        request = route.request
        if (request.method != "GET"
                or request.is_navigation_request() and request.frame != page.main_frame):
            route.abort()
            return
        try:
            resource = fetch.get("/resource", params={
                "token": job.token, "url": request.url, "kind": request.resource_type,
            })
        except httpx.HTTPError:
            route.abort()
            return
        if resource.status_code != 200:
            route.abort()
            return
        route.fulfill(body=resource.content, content_type=resource.headers["content-type"],
                      headers={"Access-Control-Allow-Origin": "*"})

    def open_page(url):
        timeout = min(28000, int((deadline - monotonic()) * 1000))
        if timeout <= 0:
            raise CareerPageError("The rendered career scan timed out")
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        page.locator("main h1").wait_for(timeout=max(1, min(
            timeout, int((deadline - monotonic()) * 1000),
        )))

    try:
        page = context.new_page()
        context.route("**/*", route_request)
        open_page(job.url)
        if only := DETAIL.fullmatch(entry.path):
            identifiers = [only[1]]
        else:
            hrefs = page.locator("main a:visible").evaluate_all(
                "(links) => links.slice(0, 500).map(link => link.getAttribute('href'))",
            )
            identifiers = sorted({match[1] for href in hrefs if href
                                  and (match := DETAIL.fullmatch(href))})
            if not identifiers:
                raise CareerPageError("The rendered board has no readable public postings")
        selected = [ident for ident in identifiers if not job.after or ident > job.after]
        selected = selected or identifiers
        rows = []
        checked = 0
        for ident in selected[:5]:
            url = f"https://{entry.netloc}/careers/{ident}"
            try:
                if not DETAIL.fullmatch(entry.path):
                    open_page(url)
                row = page.locator("main").evaluate(
                    """(main) => {
                        const title = main.querySelector("h1");
                        const subtitle = title?.parentElement?.parentElement?.innerText
                            .split("\\n").slice(1).join(" ").trim() ?? "";
                        const location = subtitle.split(" - ").at(-1);
                        const name = title?.innerText.trim() ?? "";
                        const lines = main.innerText.split("\\n");
                        const start = lines.findIndex(line => line.trim() === name);
                        const description = lines.slice(start + 2).join("\\n")
                            .split(/^Apply (?:for|to) this (?:Job|Position)$/im)[0].trim();
                        return {title: name, location, description: description.slice(0, 20000)};
                    }""",
                )
                if row["title"] and len(row["description"]) > len(row["title"]):
                    rows.append({**row, "id": ident, "url": url})
            except (BrowserError, CareerPageError):
                if monotonic() >= deadline:
                    break
            checked += 1
        if not rows:
            raise CareerPageError("The rendered board's posting details could not be read")
        more = checked < len(selected)
        return {"rows": rows, "available": len(identifiers), "checked": checked,
                "after": selected[checked - 1] if checked and more else None,
                "failed": checked - len(rows), "backfill_complete": not more}
    finally:
        context.close()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"status": "ready"}


@app.post("/render")
def render(job: RenderJob):
    from playwright.sync_api import Error as BrowserError
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as playwright, httpx.Client(
            transport=httpx.HTTPTransport(uds=FETCH_SOCKET), base_url="http://fetch",
            timeout=9, trust_env=False,
        ) as fetch:
            browser = playwright.chromium.launch(timeout=7000)
            try:
                return render_board(browser, job, fetch)
            finally:
                browser.close()
    except (BrowserError, ValueError):
        raise APIError(422, "The rendered public browser scan could not be completed") from None


if __name__ == "__main__":
    import uvicorn

    os.umask(0o007)
    uvicorn.run(app, uds=RENDER_SOCKET, access_log=False, limit_concurrency=4)
