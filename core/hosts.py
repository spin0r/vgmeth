"""
Supported image hosts registry.

To add a new host:
  1. Add its domain string to IMAGE_HOSTS
  2. Add a matching entry in HOST_MAP pointing to the extractor method name
"""

IMAGE_HOSTS = [
    'imx.to',
    'imagebam.com',
    'pixhost.to',
    'imgbox.com',
    'vipr.im',
    'imagetwist.com',
    'postimg.cc',
    'postimg.org',
    'turboimagehost.com',
    'imgur.com',
    'fastpic.org',
    'imgxxt.in',
    'imgdrive.net',
    'pimpandhost.com',
    'imagevenue.com',
]

# Checked in order; first match wins.
HOST_MAP = [
    ('imx.to',              'extract_imx_to'),
    ('imagebam.com',        'extract_imagebam'),
    ('pixhost.to',          'extract_pixhost'),
    ('vipr.im',             'extract_vipr_im'),
    ('imagetwist.com',      'extract_imagetwist'),
    ('postimg.cc',          'extract_postimg'),
    ('postimg.org',         'extract_postimg'),
    ('imgbox.com',          'extract_imgbox'),
    ('turboimagehost.com',  'extract_turboimagehost'),
    ('imgur.com',           'extract_imgur'),
    ('fastpic.org',         'extract_fastpic'),
    ('imgxxt.in',           'extract_imgxxt'),
    ('imgdrive.net',        'extract_imgdrive'),
    ('pimpandhost.com',     'extract_pimpandhost'),
    ('imagevenue.com',      'extract_imagevenue'),
]
