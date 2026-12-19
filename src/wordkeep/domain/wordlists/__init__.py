"""维护个人词典、停用词和普通词的归属规则。

WordListSnapshot(dictionary, stopwords) 接受两份原始文本，words 返回
分析用的有效词条。parse_word_list 按行验证文本，返回去重后的词语集合。
memberships(words) 按首次出现的顺序返回词语及其生效归属。
with_membership(words, target) 接收单个词或一批词，返回调整归属后的快照。
replace_list(kind, text) 返回整表替换后的快照和需要从另一张表移动的词。

>>> source = WordListSnapshot()
>>> updated = source.with_membership(["拾言", "散步"], Membership.DICTIONARY)
>>> updated.membership("拾言") == Membership.DICTIONARY
True
>>> updated.with_membership("拾言", Membership.NORMAL).words.dictionary == {"散步"}
True
"""

from wordkeep.domain.wordlists.snapshot import (
    Membership,
    WordListSnapshot,
    parse_word_list,
)

__all__ = ["Membership", "WordListSnapshot", "parse_word_list"]
