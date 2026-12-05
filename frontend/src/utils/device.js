export function getDeviceId() {
  let deviceId = localStorage.getItem('intellishield_device_id')

  if (!deviceId) {
    deviceId = crypto.randomUUID()

    localStorage.setItem(
      'intellishield_device_id',
      deviceId
    )
  }

  return deviceId
}