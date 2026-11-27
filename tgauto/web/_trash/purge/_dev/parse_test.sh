#!/system/bin/sh
# PC28 下注字符串解析验证（busybox awk 版，验证「从右切数字」切分规则）
# 用法: sh parse_test.sh

A="大双159 小单509 大单312 小双732 对子172 a0/1700 a1/1773 a2/1736 a3/1750 a4/1784 a5/914 a6/1717 a7/1764 a9/1736 a8/1773 b0/1321 b1/1544 b2/1474 b3/1516 b4/1394 b5/1394 b6/1550 b7/994 b9/1357 b8/1460 c0/1601 c1/1633 c2/1647 c3/1656 c4/1673 c5/1544 c6/1544 c7/1411 c8/1411 c9/1431"
B="大双/238 小单/189 大单/959 小双/274 对子/1297 A0/1025 A1/1603 A2/1633 A3/1656 A4/1673 A5/1544 A6/1544 A7/1411 A8/1411 A9/1431 B0/1321 B1/1544 B2/1474 B3/1516 B4/1394 B5/1394 B6/1550 B7/994 B8/1460 B9/1357 C0/1601 C1/1633 C2/1647 C3/1656 C4/1673 C5/1544 C6/1544 C7/1411 C8/1411 C9/1431 小/116 单/51 A大/219 A小/18 B大/2665 C大/18 C小/95 A单/18 A双/41 B单/504 B双/18 C单/219 C双/18"

run() {
  printf '%s' "$1" | awk -v tag="$2" '
  BEGIN {
    VALID="大单 大双 小单 小双 大 小 单 双 对子 豹子 顺子 半顺 杂六 龙 虎 边 中"
    for (p=1;p<=3;p++){ L=substr("ABC",p,1);
      VALID=VALID" "L"大 "L"小 "L"单 "L"双"
      for(i=0;i<10;i++) VALID=VALID" "L i }
    for(i=0;i<=27;i++) VALID=VALID" "i
    n=split(VALID,va," "); for(i=1;i<=n;i++) OK[va[i]]=1
  }
  {
    cnt=0; total=0; bad=""
    for (i=1;i<=NF;i++){
      t=$i
      # 斜杠式: 内容/金额
      if (match(t, /\//)) {
        w=substr(t,1,RSTART-1); a=substr(t,RSTART+1)
        sub(/^[ \t]+/,"",w); sub(/[ \t]+$/,"",w)
      } else {
        # 裸序列: 尾部连续数字为金额，前面为内容词
        if (match(t, /[0-9]+$/)) { a=substr(t,RSTART); w=substr(t,1,RSTART-1) }
        else { bad=bad" ["t":无金额]"; continue }
      }
      # 大小写归一：首字母 a/b/c → A/B/C
      if (w ~ /^[abc]/) w=toupper(substr(w,1,1)) substr(w,2)
      if (a !~ /^[0-9]+$/) { bad=bad" ["t":金额非数字]"; continue }
      if (!(w in OK)) bad=bad" ["t":内容非法:"w"]"
      cnt++; total+=a
    }
    printf "=== %s ===\n组数=%d 总金额=%d 异常=%s\n", tag, cnt, total, (bad==""?"无":bad)
  }'
}

echo "--- 写法A 裸序列 ---"
run "$A" "A裸序列"
echo "--- 写法B 斜杠式 ---"
run "$B" "B斜杠式"