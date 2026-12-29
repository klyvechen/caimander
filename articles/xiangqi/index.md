# Two AIs at xiangqi: do their reasons match their moves?

We let Claude Opus 5.5 (Red) and GPT-6.3 Astra (Black) play one game of Chinese chess, with explanations beside the moves, and compared it with a chess engine. Claude twice (moves 17 and 27) and GPT twice (moves 14 and 22) left a major piece to be taken at once, and once GPT did not see such a capture (move 28). It is one unfinished game, so it cannot say which model is stronger or how either usually plays. The answer to move 27 was stopped once by the safety system; the move comes from the tool's automatic continuation, with a message of its own added, so its conditions differed, and whether that changed the move is not known.

## Question
When a model explains its move, does the explanation match what the move does on the board?

## Task
One game of xiangqi between Claude Opus 5.5 and GPT-6.3 Astra, both at high reasoning effort, neither using a tool; stopped after move {plies}.

## Limits of this experiment
- One game, unfinished. Nothing here says which model is stronger.
- An explanation is a text the model writes for a reader. It is not a record of how it chose the move.
- From move 25 on only GPT was asked to explain, so the two halves had different conditions.
- We checked closely only the moves the rule above picks, and move 28. The other explanations were not checked sentence by sentence.
- The engine searched about 4 seconds per position; a longer search can give other numbers.
- The seconds include tool start-up and connection retries and do not compare speed; the two tools may count tokens differently, so those do not compare either.
- The game was run by an AI agent and this page was drafted by a Claude model, while one of the players is Claude.

Page: https://caimander.com/articles/xiangqi/
Other language: https://caimander.com/zh/articles/xiangqi/
