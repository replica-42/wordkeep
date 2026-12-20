# Third-party notices

The release includes CPython, Python runtime dependencies, Source Han Serif CN
and HanLP model resources.
Copyright notices and full license texts are distributed in `licenses/`;
`licenses/packages.json` records bundled dependency versions and license paths.
Python notices include the PyInstaller bootloader.

## wordcloud

- Source: https://github.com/amueller/word_cloud
- License: MIT
- Copyright (c) 2012 Andreas Christian Mueller.

The original copyright and full MIT notice are included in `licenses/python/wordcloud/`.
Word clouds and text masks use fonts selected by the user.

## Source Han Serif CN

Wordkeep uses the unmodified Simplified Chinese variable font for reading,
annual reviews and share cards.

- [Source Han Serif CN 2.003](https://github.com/adobe-fonts/source-han-serif/blob/release/Variable/TTF/Subset/SourceHanSerifCN-VF.ttf)
- Copyright 2017–2022 Adobe, with Reserved Font Name "Source".
- SIL Open Font License 1.1. The full copyright notice and license are included
  in `licenses/SourceHanSerifCN-OFL.txt`.

## HanLP model resources

- Source: https://github.com/hankcs/HanLP
- Author: Han He (hankcs) and the HanLP contributors.
- Code license: Apache-2.0.
- Model license: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International.

The release includes the following resources, with download URLs and checksums
recorded in `resources/model-manifest.json`:

- CLOSE_TOK_POS_NER_SRL_UDEP_SDP_CON_ELECTRA_SMALL_ZH (2022-06-26).
- ELECTRA tokenizer resources (2021-07-06).
- Character normalization table (2021-06-02).

Wordkeep exports the original checkpoint's ELECTRA encoder and three task heads
to ExecuTorch, and repackages the tokenizer and label vocabularies.
The resulting model resources are distributed under CC BY-NC-SA 4.0.
The full license accompanies the release.
Commercial distribution requires separate authorization from the rights holder.

- Upstream terms: https://github.com/hankcs/HanLP#license
- Model license: https://creativecommons.org/licenses/by-nc-sa/4.0/

## PyInstaller

The PyInstaller bootloader license exception permits distributing bundled
applications under their own license. Its copyright, license and exception are
included in the generated Python notices.
