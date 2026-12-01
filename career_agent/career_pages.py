"""Read bounded JobPosting data from saved or explicitly approved career pages."""

import json
import re
import socket
import ssl
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from ipaddress import ip_address
from threading import Timer
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

AGENT = "CareerAgent"
LIMIT = 512_000
CAREER_PATH = re.compile(r"/[A-Za-z0-9._~/-]+")
NON_LISTING_PATH = {
    ".", "..", "account", "apply", "delete", "login", "logout", "register", "signin", "sign-in",
    "signup", "sign-up", "subscribe", "unsubscribe",
}


class CareerPageError(ValueError):
    """A career page failure with a fixed message suitable for the owner dashboard."""


class CareerPageRateLimited(CareerPageError):
    def __init__(self, retry_after):
        super().__init__("Career site rate limit reached")
        self.retry_after = (min(int(retry_after), 86400)
                            if re.fullmatch(r"[0-9]{1,8}", retry_after) else 0)


class CareerPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts = []
        self.links = []
        self.script = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.script = []
        if tag == "a" and attrs.get("href") and len(self.links) < 200:
            self.links.append(attrs["href"])

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.scripts.append("".join(self.script))
            self.script = None


def public_url(url):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.netloc != host or len(url) > 2000
            or any(ord(char) <= 32 or ord(char) >= 127 or char == "\\" for char in url)
            or "." not in host or host.endswith((".localhost", ".local", ".internal"))
            or not host.rsplit(".", 1)[-1].isalpha()):
        raise ValueError("Use a public HTTPS URL with a DNS hostname")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def career_scope(url):
    page = urlsplit(url)
    path = page.path.rstrip("/")
    if page.query or not listing_path(path):
        raise ValueError("Use a query-free career section URL such as https://example.com/careers")
    return path + "/"


def listing_path(path):
    segments = path.lower().strip("/").split("/")
    return (bool(CAREER_PATH.fullmatch(path)) and "//" not in path
            and not NON_LISTING_PATH.intersection(segments))


def linked_career_pages(entry, links):
    origin = urlsplit(entry).netloc
    scope = career_scope(entry)
    pages = set()
    for link in links:
        try:
            url = public_url(urljoin(entry, link))
        except ValueError:
            continue
        parts = urlsplit(url)
        if (parts.netloc == origin and not parts.query and parts.path.startswith(scope)
                and parts.path.rstrip("/") != scope.rstrip("/") and listing_path(parts.path)):
            pages.add(url)
    return sorted(pages)


def job_nodes(value):
    pending = [value]
    count = 0
    while pending:
        count += 1
        if count > 500:
            raise CareerPageError("Structured job data exceeded the node limit")
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(reversed(node))
        if isinstance(node, dict):
            kind = node.get("@type")
            if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
                yield node
            if "@graph" in node:
                pending.append(node["@graph"])


def extract_page(html):
    if len(html.encode()) > LIMIT:
        raise CareerPageError("The career page exceeds the 512 KB scan limit")
    parser = CareerPage()
    parser.feed(html)
    parser.close()
    if len(parser.scripts) > 30:
        raise CareerPageError("The career page has too many JSON-LD blocks")
    try:
        jobs = [node for script in parser.scripts for node in job_nodes(json.loads(script))]
    except (json.JSONDecodeError, RecursionError):
        raise CareerPageError("The career page contains invalid JSON-LD") from None
    if len(jobs) > 100:
        raise CareerPageError("The career page contains more than 100 structured postings")
    return jobs, parser.links


def posting_url(page_url, raw_url):
    if raw_url is None:
        return page_url
    if not isinstance(raw_url, str):
        raise CareerPageError("The career page contains an invalid posting URL")
    try:
        resolved = public_url(urljoin(page_url, raw_url))
    except ValueError:
        raise CareerPageError("The career page contains an invalid posting URL") from None
    if urlsplit(resolved).hostname != urlsplit(page_url).hostname:
        raise CareerPageError("The structured posting URL is outside the approved employer host")
    return resolved


def public_address(host):
    try:
        addresses = {
            ip_address(result[4][0])
            for result in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        }
    except socket.gaierror:
        raise CareerPageError("The career site hostname could not be resolved") from None
    if not addresses or any(
        not address.is_global or address.is_multicast or address.is_reserved or (
            address.version == 6 and (int(address) >> 125 != 1 or address.sixtofour
                                      or address.teredo)
        ) for address in addresses
    ):
        raise CareerPageError("The career page host must resolve only to public addresses")
    return str(min(addresses, key=lambda address: (address.version, int(address))))


class PinnedConnection(HTTPSConnection):
    def __init__(self, hostname, address):
        self.tls_context = ssl.create_default_context()
        super().__init__(hostname, port=443, timeout=5, context=self.tls_context)
        self.address = address

    def connect(self):
        connection = socket.create_connection((self.address, 443), timeout=self.timeout)
        try:
            self.sock = self.tls_context.wrap_socket(connection, server_hostname=self.host)
        except BaseException:
            connection.close()
            raise


def interrupt_read(connection_socket):
    try:
        connection_socket.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def read_page_response(host, address, target, allowed_type, *, allow_missing=False):
    connection = PinnedConnection(host, address)
    resource = "robots.txt" if allow_missing else "career page"
    deadline = None
    try:
        connection.request("GET", target, headers={"User-Agent": AGENT, "Accept": allowed_type})
        deadline = Timer(10, interrupt_read, args=(connection.sock,))
        deadline.daemon = True
        deadline.start()
        with connection.getresponse() as response:
            if response.status == 429:
                raise CareerPageRateLimited(response.getheader("Retry-After", ""))
            if allow_missing and response.status in (404, 410):
                return ""
            if 300 <= response.status < 400:
                raise CareerPageError(f"The {resource} redirected. Check the final URL.")
            if response.status in (401, 403):
                raise CareerPageError(f"Access to {resource} denied (HTTP {response.status}).")
            if response.status != 200:
                raise CareerPageError(f"The {resource} returned HTTP {response.status}.")
            content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != allowed_type:
                raise CareerPageError(f"The {resource} did not return {allowed_type}.")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise CareerPageError(f"The {resource} returned unsupported compression.")
            content = response.read(LIMIT + 1)
            if len(content) > LIMIT:
                raise CareerPageError(f"The {resource} exceeds the 512 KB scan limit.")
            return content.decode("utf-8")
    except UnicodeDecodeError:
        raise CareerPageError(f"The {resource} could not be read as UTF-8.") from None
    except (OSError, HTTPException):
        raise CareerPageError(f"Could not retrieve the {resource} over HTTPS.") from None
    finally:
        if deadline is not None:
            deadline.cancel()
        connection.close()


def robots_policy(robots):
    rules = ["User-agent: *"]
    for line in robots.splitlines():
        directive, _, rule = line.partition("#")[0].partition(":")
        directive, rule = directive.strip().lower(), rule.strip()
        if (directive in {"allow", "disallow"} and ("*" in rule or "$" in rule)
                or directive in {"crawl-delay", "request-rate"} and rule):
            raise CareerPageError("The site's robots rules require manual enrollment review")
        if directive == "disallow" and rule:
            rules.append("Disallow: " + rule)
    policy = RobotFileParser()
    policy.parse(rules)
    return policy


class CareerPageReader:
    def __init__(self, url):
        self.host = urlsplit(public_url(url)).hostname
        self.address = public_address(self.host)
        robots = read_page_response(self.host, self.address, "/robots.txt", "text/plain",
                                    allow_missing=True)
        self.policy = robots_policy(robots)

    def allows(self, url):
        return urlsplit(url).netloc == self.host and self.policy.can_fetch(AGENT, url)

    def read(self, url):
        page = urlsplit(public_url(url))
        if not self.allows(url):
            raise CareerPageError("Robots rules or the approved hostname block this career page")
        target = urlunsplit(("", "", page.path or "/", page.query, ""))
        return read_page_response(self.host, self.address, target, "text/html")


def fetch_career_page(url):
    return CareerPageReader(url).read(url)
