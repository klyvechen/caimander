# 两个 AI 下象棋：理由和走法对得上吗？

只有一盘、没有下完：Claude Opus 5.5 和 GPT-6.3 Astra 下中国象棋，各有两次让大子下一步就能被吃掉。不能说明谁比较强。

## 问题
模型解说自己的棋时，说的理由和棋盘上实际发生的事对得上吗？

## 任务
Claude Opus 5.5 对 GPT-6.3 Astra 一盘中国象棋，推理强度都是 high、都没有用到工具；第 30 步后停止。

## 这个实验的限制
- 只有一盘，而且没下完，看不出哪个模型比较强。
- 解说是模型写给读者的说法，不等于它实际怎么决定这步棋。
- 第 25 步起只有 GPT 要写解说，前后两段条件不同。
- 仔细核对的只有上面规则挑出的步和第 28 步，其他解说没有逐句查核。
- 引擎每个局面只算约 4 秒，算久一点分数可能不同。
- 秒数含工具启动与连接重试，不能拿来比快慢；两家 token 算法未必相同，两边不互比。
- 主持这盘棋的是 AI agent，这页的初稿也是 Claude 模型写的，而其中一位棋手就是 Claude。

页面: https://caimander.com/zh-hans/articles/xiangqi/
另一种语言: https://caimander.com/articles/xiangqi/

由繁体自动转换，用词有误请回报：https://github.com/klyvechen/caimander/issues/new
