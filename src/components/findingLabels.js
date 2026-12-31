/** What each signal and finding is called in the interface. */
export const LABELS = {
  // Edit log
  external_paste:        'Pasted from outside',
  bulk_insert:           'Code appeared at once',
  rapid_typing:          'Unusually fast typing',
  linear_typing:         'Typed without corrections',
  absence_then_solution: 'Away, then a solution',
  submission_mismatch:   'Submission doesn’t match recording',
  unexpected_text:       'Unrecorded code',
  monitoring_gap:        'Gap in the recording',
  missing_batches:       'Parts of the recording missing',
  camera_check_off:      'Camera off',
  screen_check_off:      'Screen not shared',
  detector_off:          'Face and phone check not working',
  opened_twice:          'Open in two places',
  code_similarity:       'Similar code found',
  // Browser signals
  no_face:               'No face in view',
  multiple_faces:        'Someone else in view',
  phone_detected:        'Possible phone in view',
  camera_off:            'Camera is off',
  virtual_camera:        'Virtual camera in use',
  looking_away:          'Often looking to one side',
  multiple_monitors:     'Extra monitor connected',
  screen_share_stopped:  'Screen not shared',
  tab_switch:            'Switched to another tab',
  window_blur:           'Left the window',
  fullscreen_exit:       'Left full screen',
  clipboard_paste:       'Pasted text',
  clipboard_copy:        'Copied text',
  large_paste:           'Large paste',
  right_click:           'Right click',
  devtools_open:         'Developer tools may be open',
}

const titleCase = (s = '') => s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
export const labelFor = (type) => LABELS[type] ?? titleCase(type)
