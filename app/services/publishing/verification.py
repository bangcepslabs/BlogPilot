"""Bounded verification of public Tistory pages."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = False
        self.title_parts: list[str] = []
        self.canonical: str | None = None
        self.robots = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == "title":
            self.title = True
        if tag.lower() == "meta" and attrs.get("name", "").lower() == "robots":
            self.robots = attrs.get("content", "").lower()
        if tag.lower() == "link" and attrs.get("rel", "").lower() == "canonical":
            self.canonical = attrs.get("href")

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.title = False

    def handle_data(self, data):
        if self.title:
            self.title_parts.append(data)


@dataclass(frozen=True)
class VerifiedPublication:
    url: str
    title: str


def _allowed(url: str) -> bool:
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower().rstrip(".")
        return p.scheme == "https" and host.endswith(".tistory.com") and host.count(".") >= 2 and p.port in {None, 443} and not p.username and not p.password
    except ValueError:
        return False


def verify_publication(url: str, expected_title: str, *, client: httpx.Client | None = None) -> VerifiedPublication:
    if not _allowed(url):
        raise ValueError("공개 URL은 HTTPS 티스토리 블로그 주소만 허용한다.")
    own_client = client is None
    active = client or httpx.Client(timeout=httpx.Timeout(8, connect=3), follow_redirects=False)
    current = url
    try:
        for _ in range(4):
            response = active.get(current, follow_redirects=False)
            if response.status_code in {301, 302, 303, 307, 308}:
                current = urljoin(current, response.headers.get("location", ""))
                if not _allowed(current):
                    raise ValueError("공개 URL이 허용되지 않은 도메인으로 이동했다.")
                continue
            if response.status_code in {401, 403}:
                raise ValueError("공개 페이지가 로그인 또는 접근 권한을 요구한다.")
            if response.status_code == 404:
                raise ValueError("공개 페이지를 찾을 수 없다.")
            response.raise_for_status()
            if "html" not in response.headers.get("content-type", "").lower() or len(response.content) > 1_000_000:
                raise ValueError("공개 페이지 응답 형식 또는 크기가 올바르지 않다.")
            page = _Page()
            page.feed(response.text[:1_000_000])
            title = re.sub(r"\s+", " ", " ".join(page.title_parts)).strip()
            low = (str(response.url) + " " + title).lower()
            if "login" in low or "로그인" in title.lower():
                raise ValueError("로그인 화면이 반환되어 공개 여부를 확인할 수 없다.")
            if any(word in title.lower() for word in ("삭제된", "비공개", "존재하지 않는")) or "noindex" in page.robots:
                raise ValueError("페이지가 비공개 또는 삭제 상태로 보인다.")
            normalize = lambda value: re.sub(r"\s+", " ", value).strip().casefold()
            if not title or normalize(title) != normalize(expected_title):
                raise ValueError("공개 페이지 제목이 게시글 제목과 일치하지 않는다.")
            return VerifiedPublication(str(response.url), title)
        raise ValueError("공개 페이지 리다이렉트 횟수가 한도를 넘었다.")
    finally:
        if own_client:
            active.close()
