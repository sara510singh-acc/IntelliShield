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

export function getRememberDeviceToken() {
  return localStorage.getItem('intellishield_device_trust') || undefined
}

export function rememberDevice(token) {
  localStorage.setItem('intellishield_device_trust', token)
}
