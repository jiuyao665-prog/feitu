#!/system/bin/sh
# 纯 awk 结构自检：括号配平 + 关键常量/字段存在性（无需 python）
F=/sdcard/Download/tgauto/web/play_model.py
echo "== file: $F"
ls -l "$F"

echo "== brace balance"
awk '
{
  line=$0
  # 去掉注释段（简化：行内 # 之后）
  sub(/#.*/, "", line)
  n=gsub(/\{/,"{",line); m=gsub(/\}/,"}",line)
  ob+=n; cb+=m
  # 去掉字符串字面量里的括号：粗略按引号对切除
}
END{
  printf "{ = %d   } = %d   diff = %d\n", ob, cb, ob-cb
  if(ob==cb) print "BRACE_OK"; else print "BRACE_BAD"
}' "$F"

echo "== key symbols"
for s in BET_CONTENT_RULES BET_CONTENT_WORDS PLAY_DEFAULT PLAY_ENUMS PLAY_RANGES PLAY_FIELDS E_PLAY_BS; do
  c=$(grep -c "^$s" "$F")
  printf "%-22s decl=%s\n" "$s" "$c"
done

echo "== chase maxTotal"
grep -n "maxTotal" "$F"

echo "== betString hook"
grep -n "_fn == \"betString\"" "$F"

echo "== play_default.json"
ls -l /sdcard/Download/tgauto/web/play_default.json 2>&1
