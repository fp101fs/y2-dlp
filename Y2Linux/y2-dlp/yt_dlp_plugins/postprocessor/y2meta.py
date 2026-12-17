"""yt-dlp plugin: y2-dlp's tags (`--use-postprocessor Y2Meta:when=pre_process`).

Runs before the file name is chosen, so the output folder and the tags from
--embed-metadata both use it. The rules live in y2_dlp/metadata.py
(unit-tested); y2-dlp puts its own directory on yt-dlp's plugin and module path.
"""

from yt_dlp.postprocessor.common import PostProcessor

try:
    from y2_dlp.metadata import music_metadata
except ImportError:  # y2-dlp not on the path: leave yt-dlp's metadata alone
    music_metadata = None


class Y2MetaPP(PostProcessor):
    def run(self, info):
        if music_metadata is not None:
            info.update(music_metadata(info))
        return [], info
