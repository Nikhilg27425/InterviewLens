/**
 * useWebRTC — camera, microphone and screen from candidate to interviewer, signaled
 * over the interview WebSocket.
 *
 * Negotiation:
 *   - The candidate always makes the offer. It (re)offers when its socket
 *     connects, when an interviewer joins the room, and when an interviewer
 *     sends `webrtc_request` (sent by the interviewer on connect).
 *   - Every offer carries an `offer_id`; answers and ICE candidates echo it so
 *     messages from a superseded negotiation are ignored.
 *   - Remote ICE candidates are queued until the remote description is set.
 *
 * Audio goes both ways. The interviewer's side is silent until setTalking(true).
 * Nothing is recorded.
 *
 * Usage:
 *   // Candidate (sender):
 *   const { localStream, startVideo, stopVideo, connectionState } =
 *     useWebRTC({ role: 'candidate', send, subscribe, connected, screenStream })
 *
 *   // Interviewer (receiver):
 *   const { remoteStream, remoteScreen, connectionState } =
 *     useWebRTC({ role: 'interviewer', send, subscribe, connected })
 */
import { useState, useEffect, useRef, useCallback } from 'react'
import { iceServersAPI } from '../services/api'

// Used when the server's own list can't be loaded
const DEFAULT_ICE_SERVERS = [{ urls: 'stun:stun.l.google.com:19302' }]

const MIC = { echoCancellation: true, noiseSuppression: true, autoGainControl: true }

const OFFER_DEBOUNCE_MS = 300

export function useWebRTC({ role, send, subscribe, connected: socketConnected, screenStream = null }) {
  const [localStream, setLocalStream]         = useState(null)
  const [remoteStream, setRemoteStream]       = useState(null)
  const [remoteScreen, setRemoteScreen]       = useState(null)
  const [connectionState, setConnectionState] = useState('new')

  const [muted, setMutedState]                = useState(false)    // candidate's microphone
  const [talkStream, setTalkStream]           = useState(null)     // interviewer's microphone, while on

  // Negotiation waits for the server list; without it a strict network can't connect
  const iceServersRef = useRef(null)
  const [iceReady, setIceReady] = useState(false)
  useEffect(() => {
    let cancelled = false
    iceServersAPI.get()
      .then(({ data }) => data.ice_servers)
      .catch(() => DEFAULT_ICE_SERVERS)
      .then((servers) => { if (!cancelled) { iceServersRef.current = servers; setIceReady(true) } })
    return () => { cancelled = true }
  }, [])
  const connected = socketConnected && iceReady

  const talkRef        = useRef(null)
  const audioSenderRef = useRef(null)   // interviewer's outgoing audio, silent until they talk
  const pcRef          = useRef(null)
  const offerIdRef     = useRef(null)
  const pendingIceRef  = useRef([])
  const localStreamRef = useRef(null)
  const offerTimerRef  = useRef(null)
  const screenRef      = useRef(null)
  screenRef.current = screenStream
  const screenIdRef    = useRef(null)   // which incoming stream is the screen, per the offer

  const closePeer = useCallback(() => {
    if (pcRef.current) {
      pcRef.current.onicecandidate = null
      pcRef.current.ontrack = null
      pcRef.current.onconnectionstatechange = null
      pcRef.current.close()
      pcRef.current = null
    }
    pendingIceRef.current = []
  }, [])

  const createPeer = useCallback((offerId) => {
    closePeer()
    const pc = new RTCPeerConnection({ iceServers: iceServersRef.current ?? DEFAULT_ICE_SERVERS })
    pcRef.current = pc
    offerIdRef.current = offerId

    pc.onconnectionstatechange = () => setConnectionState(pc.connectionState)
    pc.onicecandidate = (event) => {
      if (event.candidate) {
        send({ type: 'webrtc_ice_candidate', offer_id: offerId, candidate: event.candidate.toJSON() })
      }
    }
    pc.ontrack = (event) => {
      const stream = event.streams[0] || new MediaStream([event.track])
      if (screenIdRef.current && stream.id === screenIdRef.current) setRemoteScreen(stream)
      else setRemoteStream(stream)
    }
    setConnectionState('connecting')
    return pc
  }, [closePeer, send])

  const flushPendingIce = useCallback(async (pc) => {
    const queued = pendingIceRef.current
    pendingIceRef.current = []
    for (const c of queued) {
      try { await pc.addIceCandidate(new RTCIceCandidate(c)) } catch { /* stale */ }
    }
  }, [])

  // ── Candidate: make a fresh offer (debounced to coalesce triggers) ──
  const makeOffer = useCallback(() => {
    clearTimeout(offerTimerRef.current)
    offerTimerRef.current = setTimeout(async () => {
      const streams = [localStreamRef.current, screenRef.current].filter(Boolean)
      if (!streams.length) return
      const offerId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      const pc = createPeer(offerId)
      streams.forEach((stream) => stream.getTracks().forEach((track) => pc.addTrack(track, stream)))
      // Without a microphone, still let the interviewer be heard
      if (!localStreamRef.current?.getAudioTracks().length) pc.addTransceiver('audio', { direction: 'recvonly' })
      try {
        const offer = await pc.createOffer()
        await pc.setLocalDescription(offer)
        send({
          type: 'webrtc_offer', offer_id: offerId, offer: pc.localDescription.toJSON(),
          screen_stream_id: screenRef.current?.id ?? null,
        })
      } catch (err) {
        console.error('[webrtc] failed to create offer', err)
      }
    }, OFFER_DEBOUNCE_MS)
  }, [createPeer, send])

  // ── Candidate: acquire camera and microphone ──
  const startVideo = useCallback(async ({ audio = true, camera = true } = {}) => {
    if (localStreamRef.current) return localStreamRef.current
    if (!audio && !camera) return null
    const video = camera && { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' }
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video, audio: audio && MIC })
    } catch (err) {
      if (!audio || !camera) throw err
      stream = await navigator.mediaDevices.getUserMedia({ video, audio: false })   // no microphone
    }
    localStreamRef.current = stream
    setLocalStream(stream)
    return stream
  }, [])

  const stopVideo = useCallback(() => {
    clearTimeout(offerTimerRef.current)
    localStreamRef.current?.getTracks().forEach((t) => t.stop())
    localStreamRef.current = null
    setLocalStream(null)
    closePeer()
    setConnectionState('closed')
  }, [closePeer])

  /** Candidate: mute or unmute the microphone. */
  const setMuted = useCallback((next) => {
    localStreamRef.current?.getAudioTracks().forEach((t) => { t.enabled = !next })
    setMutedState(next)
  }, [])

  const stopTalking = useCallback(() => {
    talkRef.current?.getTracks().forEach((t) => t.stop())
    talkRef.current = null
    setTalkStream(null)
    audioSenderRef.current?.replaceTrack(null).catch(() => {})
  }, [])

  /** Interviewer: switch the microphone on or off. Throws if it isn't available. */
  const setTalking = useCallback(async (on) => {
    if (!on) { stopTalking(); return }
    if (talkRef.current) return
    const mic = await navigator.mediaDevices.getUserMedia({ audio: MIC })
    talkRef.current = mic
    setTalkStream(mic)
    await audioSenderRef.current?.replaceTrack(mic.getAudioTracks()[0])
  }, [stopTalking])

  // Candidate offers once the socket is ready, and again when the camera or screen changes
  useEffect(() => {
    if (role === 'candidate' && connected && (localStream || screenStream)) makeOffer()
  }, [role, connected, localStream, screenStream, makeOffer])

  // Interviewer asks any already-present candidate for a fresh offer
  useEffect(() => {
    if (role === 'interviewer' && connected) send({ type: 'webrtc_request' })
  }, [role, connected, send])

  // ── Signaling messages ──
  useEffect(() => {
    if (!subscribe) return undefined
    return subscribe(async (msg) => {
      // Only react to the other side
      if (msg.role && msg.role === role) return

      try {
        if (role === 'candidate') {
          if (msg.type === 'webrtc_request' ||
              (msg.type === 'user_joined' && msg.role === 'interviewer')) {
            makeOffer()
          } else if (msg.type === 'webrtc_answer') {
            const pc = pcRef.current
            if (!pc || msg.offer_id !== offerIdRef.current || pc.signalingState !== 'have-local-offer') return
            await pc.setRemoteDescription(new RTCSessionDescription(msg.answer))
            await flushPendingIce(pc)
          }
        } else {
          if (msg.type === 'webrtc_offer') {
            if (!iceServersRef.current) return   // we ask for a new offer once ready
            const pc = createPeer(msg.offer_id)
            screenIdRef.current = msg.screen_stream_id ?? null
            if (!msg.screen_stream_id) setRemoteScreen(null)
            await pc.setRemoteDescription(new RTCSessionDescription(msg.offer))
            await flushPendingIce(pc)
            // Open the way back now, so talking later needs no renegotiation
            const back = pc.getTransceivers().find((t) => t.receiver.track.kind === 'audio')
            audioSenderRef.current = back?.sender ?? null
            if (back) {
              back.direction = 'sendrecv'
              await back.sender.replaceTrack(talkRef.current?.getAudioTracks()[0] ?? null)
            }
            const answer = await pc.createAnswer()
            await pc.setLocalDescription(answer)
            send({ type: 'webrtc_answer', offer_id: msg.offer_id, answer: pc.localDescription.toJSON() })
          } else if (msg.type === 'user_left' && msg.role === 'candidate') {
            closePeer()
            setRemoteStream(null)
            setRemoteScreen(null)
            setConnectionState('disconnected')
          }
        }

        if (msg.type === 'webrtc_ice_candidate' && msg.candidate) {
          if (msg.offer_id !== offerIdRef.current) return
          const pc = pcRef.current
          if (pc?.remoteDescription) {
            await pc.addIceCandidate(new RTCIceCandidate(msg.candidate))
          } else {
            pendingIceRef.current.push(msg.candidate)
          }
        }
      } catch (err) {
        console.error(`[webrtc:${role}] signaling error`, err)
      }
    })
  }, [subscribe, role, send, makeOffer, createPeer, closePeer, flushPendingIce])

  // Cleanup on unmount
  useEffect(() => () => {
    clearTimeout(offerTimerRef.current)
    localStreamRef.current?.getTracks().forEach((t) => t.stop())
    talkRef.current?.getTracks().forEach((t) => t.stop())
    closePeer()
  }, [closePeer])

  return { localStream, remoteStream, remoteScreen, connectionState, muted, setMuted, talkStream, setTalking, startVideo, stopVideo }
}
