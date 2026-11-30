"""Read bounded JobPosting data from saved or explicitly approved career pages."""

import json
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


def job_nodes(value):
    pending = [value]
    count = 0
    while pending:
        count += 1
        if count > 500:
            raise ValueError("Structured data exceeded the node limit")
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
        raise ValueError("The page snapshot exceeds 512 KB")
    parser = CareerPage()
    parser.feed(html)
    parser.close()
    if len(parser.scripts) > 30:
        raise ValueError("The page has too many JSON-LD blocks")
    try:
        jobs = [node for script in parser.scripts for node in job_nodes(json.loads(script))]
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("The page contains invalid JSON-LD") from None
    if len(jobs) > 100:
        raise ValueError("Import at most 100 postings per snapshot")
    return jobs, parser.links


def posting_url(page_url, raw_url):
    if raw_url is None:
        return page_url
    if not isinstance(raw_url, str):
        raise ValueError("The posting URL is invalid")
    resolved = public_url(urljoin(page_url, raw_url))
    if urlsplit(resolved).hostname != urlsplit(page_url).hostname:
        raise ValueError("Posting URLs must belong to the supplied employer page")
    return resolved


def public_address(host):
    addresses = {
        ip_address(result[4][0])
        for result in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    }
    if not addresses or any(
        not address.is_global or address.is_multicast or address.is_reserved or (
            address.version == 6 and (int(address) >> 125 != 1 or address.sixtofour
                                      or address.teredo)
        ) for address in addresses
    ):
        raise ValueError("The career page host must resolve only to public addresses")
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
    deadline = None
    try:
        connection.request("GET", target, headers={"User-Agent": AGENT, "Accept": allowed_type})
        deadline = Timer(10, interrupt_read, args=(connection.sock,))
        deadline.daemon = True
        deadline.start()
        with connection.getresponse() as response:
            if allow_missing and response.status in (404, 410):
                return ""
            content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
            if (response.status != 200 or content_type != allowed_type
                    or response.getheader("Content-Encoding", "identity") != "identity"):
                raise ValueError("Unsupported career page HTTP response")
            content = response.read(LIMIT + 1)
            if len(content) > LIMIT:
                raise ValueError("The career page response exceeds 512 KB")
            return content.decode("utf-8")
    except (OSError, HTTPException):
        raise ValueError("Unable to retrieve the authorized career page") from None
    finally:
        if deadline is not None:
            deadline.cancel()
        connection.close()


def fetch_career_page(url):
    page = urlsplit(public_url(url))
    address = public_address(page.hostname)
    robots = read_page_response(page.hostname, address, "/robots.txt", "text/plain",
                                allow_missing=True)
    rules = ["User-agent: *"]
    for line in robots.splitlines():
        directive, _, rule = line.partition("#")[0].partition(":")
        directive, rule = directive.strip().lower(), rule.strip()
        if (directive in {"allow", "disallow"} and ("*" in rule or "$" in rule)
                or directive in {"crawl-delay", "request-rate"} and rule):
            raise ValueError("The site's robots rules require manual enrollment review")
        if directive == "disallow" and rule:
            rules.append("Disallow: " + rule)
    policy = RobotFileParser()
    policy.parse(rules)
    if not policy.can_fetch(AGENT, url):
        raise ValueError("The site does not allow polling this career page")
    target = urlunsplit(("", "", page.path or "/", page.query, ""))
    return read_page_response(page.hostname, address, target, "text/html")
