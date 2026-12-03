# Отчёт по SDN

## Алгоритм

Контроллер отправляет `OFPFlowStatsRequest` с фильтром по IPv4 и `FORWARD_COOKIE`. Для каждого коммутатора хранится один ожидающий запрос. Части ответа с одним `xid` накапливаются до последней части. Через два интервала опроса незавершённый запрос считается просроченным, а следующий опрос получает новый `xid`.

Первый срез задаёт базу счётчиков. На следующих срезах контроллер сопоставляет записи по `flow_id` и суммирует положительные приращения пакетов и байтов по IP-источнику. Суммы делятся на прошедшее монотонное время, а байты переводятся в биты для `bps`. У новых и удалённых записей нет вклада в скорость. Уменьшение `duration` у записи с тем же `flow_id` означает, что правило установлено заново и его счётчики образуют новую базу. Если возраст новой записи успел превысить возраст предыдущей, замена по этому признаку не обнаруживается. При переподключении состояние коммутатора сбрасывается.

Когда `pps` строго превышает `max_pps`, контроллер ставит правило `priority=300` без инструкций, с матчем по IPv4-источнику и `hard_timeout` из конфигурации. Запрет хранится отдельно для каждого коммутатора и IP. Контроллер отражает его в поле `blocked`, а OVS удаляет правило по истечении тайм-аута. Диапазон `block_seconds` от 1 до 65535 соответствует полю OpenFlow 1.3.

## Проверки

Python 3.12, OSKen 2.8.1, Mininet 2.3.0 и Open vSwitch 3.3.9. Сетевые тесты запущены в отдельном пространстве имён Linux с ядровым datapath OVS.

```text
$ python -m pytest -q
.......................                                                  [100%]
23 passed
```

Штатная интеграционная проверка задания 1.

```text
$ python tests/integration/check_live.py --task 1
PASS: basic IPv4 connectivity
PASS: measured traffic, max observed pps=200.79
```

Штатная интеграционная проверка задания 2.

```text
$ python tests/integration/check_live.py --task 2
PASS: basic IPv4 connectivity
PASS: measured traffic, max observed pps=183.90
PASS: temporary drop rule installed for anomalous source
```

Mininet вывел предупреждение об ограничении ресурсов в тестовом пространстве имён. Оба прогона завершились с кодом 0.

В дополнительном прогоне h1 потерял IPv4-доступ к h4 на время блокировки, а h2 продолжал получать ответы от h4. Через 10 секунд правило исчезло, и h1 снова получил ответ.

## Срез `runtime/metrics.json`

Срез получен сразу после блокировки h1 в дополнительном прогоне. `until` задан по тем же монотонным часам, что и `monotonic_timestamp`.

```json
{
  "generated_at": "2026-12-03T14:18:59.356795+00:00",
  "switches": {
    "1": {
      "monotonic_timestamp": 1156.774214488,
      "sources": {
        "10.0.0.1": {
          "packets": 301,
          "bytes": 29498,
          "pps": 199.829,
          "bps": 156666.323
        },
        "10.0.0.4": {
          "packets": 301,
          "bytes": 29498,
          "pps": 199.829,
          "bps": 156666.323
        }
      },
      "top_talkers": [
        {
          "src_ip": "10.0.0.1",
          "pps": 199.829
        },
        {
          "src_ip": "10.0.0.4",
          "pps": 199.829
        }
      ],
      "blocked": [
        {
          "src_ip": "10.0.0.1",
          "until": 1166.774214488
        }
      ]
    }
  }
}
```

## Вывод `ovs-ofctl -O OpenFlow13 dump-flows s1`

### До блокировки

```text
OFPST_FLOW reply (OF1.3) (xid=0x2):
 cookie=0x53444e2026, duration=0.002s, table=0, n_packets=0, n_bytes=0, priority=100,ip,in_port=1,dl_dst=00:00:00:00:00:04,nw_src=10.0.0.1 actions=output:4
 cookie=0x53444e2026, duration=0.002s, table=0, n_packets=0, n_bytes=0, priority=100,ip,in_port=4,dl_dst=00:00:00:00:00:01,nw_src=10.0.0.4 actions=output:1
 cookie=0x0, duration=0.007s, table=0, n_packets=4, n_bytes=280, priority=0 actions=CONTROLLER:65535
```

### После установки блокировки

```text
OFPST_FLOW reply (OF1.3) (xid=0x2):
 cookie=0x0, duration=0.067s, table=0, n_packets=98, n_bytes=9604, hard_timeout=10, priority=300,ip,nw_src=10.0.0.1 actions=drop
 cookie=0x53444e2026, duration=2.063s, table=0, n_packets=301, n_bytes=29498, priority=100,ip,in_port=1,dl_dst=00:00:00:00:00:04,nw_src=10.0.0.1 actions=output:4
 cookie=0x53444e2026, duration=2.063s, table=0, n_packets=399, n_bytes=39102, priority=100,ip,in_port=4,dl_dst=00:00:00:00:00:01,nw_src=10.0.0.4 actions=output:1
 cookie=0x0, duration=2.068s, table=0, n_packets=23, n_bytes=1974, priority=0 actions=CONTROLLER:65535
```

### После истечения `hard_timeout`

```text
OFPST_FLOW reply (OF1.3) (xid=0x2):
 cookie=0x53444e2026, duration=12.171s, table=0, n_packets=301, n_bytes=29498, priority=100,ip,in_port=1,dl_dst=00:00:00:00:00:04,nw_src=10.0.0.1 actions=output:4
 cookie=0x53444e2026, duration=12.171s, table=0, n_packets=399, n_bytes=39102, priority=100,ip,in_port=4,dl_dst=00:00:00:00:00:01,nw_src=10.0.0.4 actions=output:1
 cookie=0x53444e2026, duration=10.094s, table=0, n_packets=0, n_bytes=0, priority=100,ip,in_port=2,dl_dst=00:00:00:00:00:04,nw_src=10.0.0.2 actions=output:4
 cookie=0x53444e2026, duration=10.092s, table=0, n_packets=0, n_bytes=0, priority=100,ip,in_port=4,dl_dst=00:00:00:00:00:02,nw_src=10.0.0.4 actions=output:2
 cookie=0x0, duration=12.176s, table=0, n_packets=36, n_bytes=2792, priority=0 actions=CONTROLLER:65535
```
