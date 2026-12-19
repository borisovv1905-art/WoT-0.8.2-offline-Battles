# Публикация изменений в форке

**Первая публикация уже выполнена.** [PR №1](https://github.com/borisovv1905-art/WoT-0.8.2-offline-Battles/pull/1) содержит LAN-версию. Для игры используй [инструкцию из main](https://github.com/borisovv1905-art/WoT-0.8.2-offline-Battles/blob/main/PLAY_TOGETHER.md). Ниже сохранены команды первой публикации. Повторять их для игры не нужно.

Команды для PowerShell из папки проекта. При первом запуске можно открыть GitHub Desktop, выбрать форк и открыть терминал репозитория. Результат — отдельная ветка на GitHub. Основная ветка main остаётся на прежней версии.

## Статистика · feature/statistics

Для проверки вдвоём можно собрать архив текущей ветки локально. Оба игрока должны обновить LAN при закрытой игре.

~~~powershell
git archive --format=zip -o ../WoT-LAN-stats.zip feature/statistics
~~~

Для публикации после проверки в игре

~~~powershell
git switch feature/statistics
git status -sb
git log --oneline origin/main..HEAD
git push -u origin feature/statistics
~~~

## Лаунчер · feature/launcher (архив)

Перед совместной проверкой можно отправить ветку в свой форк и передать другу [архив ветки](https://github.com/borisovv1905-art/WoT-0.8.2-offline-Battles/archive/refs/heads/feature/launcher.zip). Ссылка заработает после push. До этого архив можно собрать локально командой `git archive --format=zip -o ../WoT-LAN.zip feature/launcher`.

~~~powershell
git switch feature/launcher
git status -sb
git remote get-url origin
git log --oneline origin/main..HEAD
git push -u origin feature/launcher
~~~

## Первый push · архив

~~~powershell
git switch feature/holiday-lan
git status -sb
git remote get-url origin
git log --oneline origin/main..HEAD
git push -u origin feature/holiday-lan
~~~

Убедись, что origin указывает на borisovv1905-art/WoT-0.8.2-offline-Battles. Если Git запросит вход, войди в свой аккаунт GitHub. Изменения уже закоммичены. Повторять git add и git commit перед первой публикацией не требуется.

## Проверка

~~~powershell
git rev-parse HEAD
git ls-remote --heads origin refs/heads/feature/holiday-lan
~~~

Первый хеш должен совпадать с хешем во второй строке. Затем открой [ветку](https://github.com/borisovv1905-art/WoT-0.8.2-offline-Battles/tree/feature/holiday-lan) и передай другу [гайд](https://github.com/borisovv1905-art/WoT-0.8.2-offline-Battles/blob/feature/holiday-lan/PLAY_TOGETHER.md). Ссылки заработают после публикации. На главной странице main изменения станут видны после слияния.

## Дальнейшая работа

После каждого законченного этапа проверяй результат и обновляй [план](PLAN.md). Если коммит уже создан, достаточно выполнить git status -sb и git push. Для собственных изменений добавляй только файлы конкретной задачи. Например, после ручной проверки можно записать её результат в PLAN.md и выполнить следующие команды.

~~~powershell
git add -- PLAN.md
git diff --cached --check
git diff --cached
git commit -m "Записать результат проверки на двух компьютерах"
git push
~~~

Коммит с таким сообщением нужен только после реальной проверки. Если Git отклонил отправку из-за чужих изменений, сначала выполни git fetch origin и сравни ветки через git log --oneline --left-right HEAD...origin/feature/holiday-lan. Не перезаписывай историю принудительно.
