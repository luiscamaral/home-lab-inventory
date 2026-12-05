"""Store plugin that opens the SLCO Libby web app in calibre's store browser."""

store_version = 1  # Needed for dynamic plugin loading

from urllib.parse import quote

from calibre.gui2 import open_url
from calibre.gui2.store import StorePlugin
from calibre.gui2.store.basic_config import BasicStoreConfig
from calibre.gui2.store.search_result import SearchResult
from calibre.gui2.store.web_store_dialog import WebStoreDialog
from qt.core import QUrl

LIBRARY_KEY = 'slco'
HOME_URL = f'https://libbyapp.com/library/{LIBRARY_KEY}'


def search_url(query: str) -> str:
    """Libby web search page for this library. Built locally, no network call."""
    return f'https://libbyapp.com/search/{LIBRARY_KEY}/search/query-{quote(query, safe="")}/page-1'


class LibbySLCOStorePlugin(BasicStoreConfig, StorePlugin):

    def open(self, gui=None, parent=None, detail_item=None, external=False):
        url = detail_item or HOME_URL
        if external or self.config.get('open_external', False):
            open_url(QUrl(url))
            return
        d = WebStoreDialog(self.gui, HOME_URL, parent, detail_item)
        d.setWindowTitle(self.name)
        d.set_tags(self.config.get('tags', ''))
        d.exec()

    def search(self, query, max_results=10, timeout=60):
        """Return one result that opens Libby's own search page for the query."""
        if isinstance(query, bytes):
            query = query.decode('utf-8', 'replace')
        query = (query or '').strip()
        if not query:
            return
        s = SearchResult()
        s.title = f'Search SLCO Libby for: {query}'
        s.author = 'Salt Lake County Library'
        s.price = '$0.00'
        s.drm = SearchResult.DRM_LOCKED
        s.formats = 'EPUB'
        s.detail_item = search_url(query)
        yield s
