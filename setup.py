from setuptools import setup

from pathlib import Path

this_directory = Path(__file__).parent
exec((this_directory / 'webtiles/version.py').read_text())

short_description = ("A simple client library for the WebTiles server protocol"
" of the game Dungeon Crawl: Stone Soup")
long_description = (this_directory / "README.md").read_text()

setup(
    name='webtiles',
    version=__version__,
    description=short_description,
    long_description=long_description,
    long_description_content_type='text/markdown',
    url='https://github.com/gammafunk/webtiles',
    author='gammafunk',
    author_email='gammafunk@gmail.com',
    packages=['webtiles'],
    setup_requires = ['websockets'],
    entry_points={
        'console_scripts': [
            'update-dcss-rc=webtiles.updaterc:main',
            'webtiles-client=webtiles.gameclient:main',
        ],
    },
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Topic :: Games/Entertainment :: Role-Playing",
        "License :: OSI Approved :: GNU General Public License v2 (GPLv2)",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
    ],
    platforms='all',
    license='GPLv2',
)
