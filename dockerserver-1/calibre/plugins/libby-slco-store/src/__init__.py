"""Libby store entry for the Salt Lake County Library (SLCO).

Adds "Libby - Salt Lake County Library" to calibre's Get books. It opens the
official libbyapp.com web app inside calibre's built-in store browser, so you
can browse, borrow and download loans without leaving calibre.

It calls no Libby or OverDrive API. It only opens the public web app.
"""

from calibre.customize import StoreBase


class LibbySLCOStore(StoreBase):
    name = 'Libby - Salt Lake County Library'
    description = 'Browse and borrow from the Salt Lake County Library in the official Libby web app.'
    author = 'homelab inventory'
    version = (1, 0, 0)
    minimum_calibre_version = (6, 0, 0)
    actual_plugin = 'calibre_plugins.libby_slco_store.libby_store:LibbySLCOStorePlugin'

    drm_free_only = False
    headquarters = 'US'
    formats = ['EPUB', 'PDF']
    affiliate = False
