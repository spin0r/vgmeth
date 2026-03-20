"""
Supported image hosts registry.

To add a new host:
  1. Add its domain string to IMAGE_HOSTS
  2. Add a matching entry in HOST_MAP pointing to the extractor method name
"""

# All domains that are recognised as image host links inside thread posts
IMAGE_HOSTS = [
    'imx.to',
    'imagebam.com',
    'pixhost.to',
    'imgbox.com',
    'vipr.im',
    'postimg.cc',
    'postimg.org',
    'imagetwist.com',
    'turboimagehost.com',
    'imgur.com',
]

# Maps a domain substring -> extractor method name on ImageHostExtractor
# Checked in order; first match wins.
HOST_MAP = [
    ('imx.to',              'extract_imx_to'),
    ('imagebam.com',        'extract_imagebam'),
    ('pixhost.to',          'extract_pixhost'),
    ('vipr.im',             'extract_vipr_im'),
    ('postimg.cc',          'extract_postimg'),
    ('postimg.org',         'extract_postimg'),
    ('imgbox.com',          'extract_imgbox'),
    ('imagetwist.com',      'extract_imagetwist'),
    ('turboimagehost.com',  'extract_turboimagehost'),
    ('imgur.com',           'extract_imgur'),
]
