# Отчёт по SDN

## Как работает

Контроллер опрашивает коммутатор через `OFPFlowStatsRequest` и собирает части ответа по `xid`. Если за два интервала ответ не собрался, отправляет новый запрос.

Первый срез беру за базу. Дальше считаю разницы счётчиков для каждого потока, суммирую положительные приращения по IP и делю их на время между срезами. Для `bps` перевожу байты в биты. Прирост новой записи считаю со следующего среза. Повторную установку правила с тем же матчем можно заметить по уменьшению `duration`.

Если `pps` выше `max_pps`, контроллер ставит `drop` с приоритетом 300 для IPv4-трафика этого IP. OVS сам удаляет правило через `block_seconds`.

## Проверка

```text
$ python -m pytest -q
23 passed

$ python tests/integration/check_live.py --task 1
PASS: basic IPv4 connectivity
PASS: measured traffic, max observed pps=200.79

$ python tests/integration/check_live.py --task 2
PASS: basic IPv4 connectivity
PASS: measured traffic, max observed pps=183.90
PASS: temporary drop rule installed for anomalous source
```

Дополнительно проверил, что во время блокировки h2 по-прежнему пингует h4. Через 10 секунд правило исчезло, и h1 снова смог пинговать h4.

## `runtime/metrics.json`

```json
{
  "generated_at": "2026-12-03T14:18:59.356795+00:00",
  "switches": {
    "1": {
      "monotonic_timestamp": 1156.774214488,
      "sources": {
        "10.0.0.1": {"packets": 301, "bytes": 29498, "pps": 199.829, "bps": 156666.323},
        "10.0.0.4": {"packets": 301, "bytes": 29498, "pps": 199.829, "bps": 156666.323}
      },
      "top_talkers": [
        {"src_ip": "10.0.0.1", "pps": 199.829},
        {"src_ip": "10.0.0.4", "pps": 199.829}
      ],
      "blocked": [
        {"src_ip": "10.0.0.1", "until": 1166.774214488}
      ]
    }
  }
}
```

## `ovs-ofctl -O OpenFlow13 dump-flows s1`

Строки для `10.0.0.1` до блокировки, сразу после установки правила и после истечения тайм-аута.

```text
До блокировки
 cookie=0x53444e2026, duration=0.002s, table=0, n_packets=0, n_bytes=0, priority=100,ip,in_port=1,dl_dst=00:00:00:00:00:04,nw_src=10.0.0.1 actions=output:4

После установки drop
 cookie=0x0, duration=0.067s, table=0, n_packets=98, n_bytes=9604, hard_timeout=10, priority=300,ip,nw_src=10.0.0.1 actions=drop

После истечения hard_timeout
 cookie=0x53444e2026, duration=12.171s, table=0, n_packets=301, n_bytes=29498, priority=100,ip,in_port=1,dl_dst=00:00:00:00:00:04,nw_src=10.0.0.1 actions=output:4
```
