# Home Assistant

The package below is a Home Assistant client for the device API. It is not part of the image. It polls `/api/airplay` every 30 s and `/api/state` every 5 min, and gives these entities:

| Entity | Shows |
|---|---|
| `binary_sensor.streamy_playing` | On while music plays |
| `sensor.streamy_now_playing` | Title and artist, or `idle`; the sender and the full track are attributes |
| `binary_sensor.streamy_problem` | On when the root is writable outside an update cycle, the last update failed, there was under-voltage since boot, or a service is not active |
| `sensor.streamy_last_update` | Time of the last successful update; the read-only state, the update state, power and services are attributes |
| `sensor.streamy_data_free` | Free space on the data partition |

The actions `rest_command.streamy_reboot` and `rest_command.streamy_shutdown` reboot or power off the Pi. The package makes no dashboard: use these entities and actions in your own cards. After a shutdown, only a power cycle starts the Pi again, so give a shutdown button a confirmation. When the Pi has no power, the entities show `unavailable`.

To install it:

1. Save the package below as `packages/streamy.yaml` in the Home Assistant config, and replace `STREAMY_ADDRESS` with the address of the Pi.
2. If `configuration.yaml` has no packages yet, add:

   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```

3. Check the config (Developer tools → YAML → Check configuration), then restart Home Assistant.

## The package

```yaml
rest:
  - resource: http://STREAMY_ADDRESS:8080/api/airplay
    scan_interval: 30
    timeout: 5
    binary_sensor:
      - name: Streamy playing
        unique_id: streamy_playing
        icon: mdi:speaker
        value_template: "{{ value_json.playing }}"
    sensor:
      - name: Streamy now playing
        unique_id: streamy_now_playing
        icon: mdi:music
        # A state has a limit of 255 characters.
        value_template: >-
          {%- set t = value_json.track -%}
          {%- if value_json.playing and t -%}
            {{ (t.title ~ (' – ' ~ t.artist if t.artist else ''))[:255] }}
          {%- else -%}
            idle
          {%- endif -%}
        json_attributes:
          - sender
          - track
          - airplay_volume_db

  - resource: http://STREAMY_ADDRESS:8080/api/state
    scan_interval: 300
    timeout: 10
    binary_sensor:
      # On when the Pi needs a look. During an update cycle the root is
      # writable on purpose, so that is not a problem.
      - name: Streamy problem
        unique_id: streamy_problem
        device_class: problem
        # value_json['update'], not value_json.update: in Jinja, the dot
        # gives the update method of the dict.
        value_template: >-
          {%- set u = value_json['update'] -%}
          {%- set ro = value_json.read_only -%}
          {%- set p = value_json.power.since_boot | default({}) -%}
          {{ (not u.in_progress and not (ro.now and ro.next_boot))
             or (u.result not in [none, 'ok'])
             or p.under_voltage | default(false)
             or value_json.services.values() | reject('eq', 'active') | list | count > 0 }}
    sensor:
      - name: Streamy last update
        unique_id: streamy_last_update
        device_class: timestamp
        value_template: >-
          {%- set s = value_json['update'].last_success -%}
          {{ as_datetime(s) if s else none }}
        # A REST binary sensor cannot have attributes, so the facts behind
        # the problem sensor are here.
        json_attributes:
          - read_only
          - update
          - power
          - services
      - name: Streamy data free
        unique_id: streamy_data_free
        unit_of_measurement: GB
        device_class: data_size
        icon: mdi:sd
        value_template: >-
          {%- set d = value_json.disk.data -%}
          {{ (d.free_bytes / 1e9) | round(1) if d else none }}

# Actions rest_command.streamy_reboot and rest_command.streamy_shutdown.
# After a shutdown, only a power cycle starts the Pi again.
rest_command:
  streamy_reboot:
    url: http://STREAMY_ADDRESS:8080/api/reboot
    method: post
    timeout: 10
  streamy_shutdown:
    url: http://STREAMY_ADDRESS:8080/api/shutdown
    method: post
    timeout: 10
```

## Example cards

Standard cards only. In the markdown card, keep `content: |`: with `>`, YAML joins the lines and the table breaks.

What plays:

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: binary_sensor.streamy_playing
    name: Stereo
    icon: mdi:speaker
  - type: markdown
    content: |
      {% set sender = state_attr('sensor.streamy_now_playing', 'sender') %}
      {% if is_state('binary_sensor.streamy_playing', 'on') %}
      **{{ states('sensor.streamy_now_playing') }}**
      from {{ sender.name if sender and sender.name else 'an unknown sender' }}
      {% elif is_state('binary_sensor.streamy_playing', 'off') %}
      Not playing
      {% else %}
      Streamy does not answer
      {% endif %}
```

Admin, with all state and the two actions:

```yaml
type: vertical-stack
cards:
  - type: entities
    title: Streamy
    entities:
      - entity: binary_sensor.streamy_problem
        name: Problem
      - entity: binary_sensor.streamy_playing
        name: Playing
      - entity: sensor.streamy_now_playing
        name: Now playing
      - entity: sensor.streamy_last_update
        name: Last successful update
      - entity: sensor.streamy_data_free
        name: Data partition free
      - type: divider
      - type: button
        name: Reboot
        icon: mdi:restart
        action_name: Reboot
        tap_action:
          action: perform-action
          perform_action: rest_command.streamy_reboot
          confirmation:
            text: Reboot streamy? Music stops for about a minute.
      - type: button
        name: Shut down
        icon: mdi:power
        action_name: Shut down
        tap_action:
          action: perform-action
          perform_action: rest_command.streamy_shutdown
          confirmation:
            text: Shut down streamy? Only a power cycle starts it again.
  - type: markdown
    content: |
      {% set e = 'sensor.streamy_last_update' %}
      {% set ro = state_attr(e, 'read_only') %}
      {% set up = state_attr(e, 'update') %}
      {% set pw = state_attr(e, 'power') %}
      {% set sv = state_attr(e, 'services') %}
      {% if ro and up and pw and sv %}
      | Streamy | State |
      |---|---|
      | Read-only root | {{ 'on' if ro.now else 'OFF' }} now, {{ 'on' if ro.next_boot else 'OFF' }} at next boot |
      | Update cycle | {{ 'running' if up.in_progress else 'not running' }} |
      | Last update result | {{ up.result or 'no update yet' }} |
      | Last update attempt | {{ (as_datetime(up.last_attempt) | as_local).strftime('%Y-%m-%d %H:%M') if up.last_attempt else 'none' }} |
      | Under-voltage since boot | {{ 'YES' if pw.since_boot.under_voltage else 'no' }} |
      {% for name, st in sv.items() -%}
      | {{ name }} | {{ st }} |
      {% endfor %}
      {% else %}
      No details: streamy does not answer.
      {% endif %}
```
