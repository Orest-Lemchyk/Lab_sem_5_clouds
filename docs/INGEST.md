# Приймач вимірювань

`POST {api_url}/measurements`

## Заголовки

| Заголовок | Значення |
|---|---|
| `x-api-key` | ключ з `terraform.tfvars` |
| `Content-Type` | `application/json` |

## Схема тіла

| Поле | Тип | Правила |
|---|---|---|
| `sensor_id` | string | 1–64 символи: літери, цифри, `_ . : -` |
| `sensor_type` | string | `temperature`, `humidity`, `light` |
| `value` | number | скінченне число |
| `unit` | string | одиниця виміру (до 16 символів) |
| `location.lat` | number | −90..90 |
| `location.lon` | number | −180..180 |
| `measured_at` | string | ISO 8601, UTC (`Z` або `+00:00`) |

## Приклад

```
curl -i -X POST "$API/measurements" \
  -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"sensor_id":"temp-01","sensor_type":"temperature","value":21.5,"unit":"celsius","location":{"lat":50.45,"lon":30.52},"measured_at":"2026-01-01T10:00:00Z"}'
```

Відповідь `202 Accepted`:

```
{"message_id":"3f2a9c0e5b6d4e1f8a7b2c3d4e5f6a7b"}
```

## Коди відповіді

| Код | Причина |
|---|---|
| 202 | прийнято в чергу |
| 400 | невалідний JSON або поля; тіло `{"error":"validation_failed","details":[{"field":...,"message":...}]}` |
| 401 | відсутній або хибний ключ |
| 413 | тіло більше 8 КБ |
| 503 | не вдалося записати в чергу |

## Чому приймач лише кладе в чергу

Відповідь клієнту не залежить від БД: повільний запис чи збій бази не збільшує затримку прийому й не призводить до втрати вимірювань. Приймач швидкий і простий, а важка логіка масштабується окремо в обробнику. Черга дає повтори й DLQ без додаткового коду, а клієнт одразу дізнається, що дані прийняті (202), а не оброблені.
