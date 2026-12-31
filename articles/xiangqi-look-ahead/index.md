# Does telling an AI to look three moves ahead make it play better?

No difference to be seen in a controlled test of 12 positions: asking GPT-6.3 Astra to look three moves ahead, to check captures, to think harder or giving it a list by the rules could not be told apart from the plain question. In one whole game with “look three moves ahead” there were fewer big mistakes in the first 30 moves, but it is one game under other conditions.

## Question
When a prompt tells a model to look three moves ahead (or one of three other ways), does it lose less?

## Task
One game of xiangqi between Claude Opus 5.5 and GPT-6.3 Astra, both at high reasoning effort, answering with moves only; it ended after move 54 when a safety system stopped an answer.

## Limits of this experiment
- One unfinished game: it shows neither that the sentence works nor which model is stronger.
- It differs from the first game in more than one sentence: that game asked for explanations for 24 moves and then changed its conditions.
- Only the moves are visible; whether a model really looked ahead cannot be checked.
- The paired test has 12 positions, one game and two models: a small gain would not show.

Page: https://caimander.com/articles/xiangqi-look-ahead/
Other language: https://caimander.com/zh/articles/xiangqi-look-ahead/
