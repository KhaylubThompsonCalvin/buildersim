// Point-to-point AR measurement.
//
// Flow: AR session with camera background -> aim the center reticle at
// Point A -> Set point (frame.hitTest at screen center; DepthPoint
// preferred, Plane/Point accepted with lower confidence) -> aim at
// Point B -> Set point -> Euclidean distance from ARCore WORLD
// COORDINATES (never screen pixels, never invented scale) -> review ->
// confirm/edit/discard -> upload via the existing contract.
//
// GL note: ARCore renders nothing itself; the camera background uses
// the standard external-OES fullscreen-quad pattern from Google's
// hello_ar sample lineage (BackgroundRenderer below). VERIFY ON
// DEVICE: this file has never been compiled in this environment.
package ai.manors.buildersimcapture.ar

import android.opengl.GLES11Ext
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import ai.manors.buildersimcapture.core.*
import com.google.ar.core.*
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.UUID
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10

class MeasureActivity : ComponentActivity(), GLSurfaceView.Renderer {
    private var session: Session? = null
    private lateinit var surfaceView: GLSurfaceView
    private lateinit var statusText: TextView
    private lateinit var setPointButton: Button
    private val background = BackgroundRenderer()
    private var viewportWidth = 1
    private var viewportHeight = 1
    private var depthActive = false

    private var pointA: WorldPoint? = null
    private var pointAFromDepth = false
    private val drafts = mutableListOf<MeasurementDraft>()
    private val captureId: UUID = UUID.randomUUID()
    @Volatile private var takeHit = false

    private val jobSlug: String by lazy {
        intent.getStringExtra("job_slug") ?: ""
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        surfaceView = GLSurfaceView(this).apply {
            setEGLContextClientVersion(2)
            setRenderer(this@MeasureActivity)
            renderMode = GLSurfaceView.RENDERMODE_CONTINUOUSLY
        }
        statusText = TextView(this).apply {
            text = "Aim the center of the screen at Point A"
        }
        setPointButton = Button(this).apply {
            text = "Set point"
            setOnClickListener { takeHit = true }
        }
        val reviewButton = Button(this).apply {
            text = "Review and send"
            setOnClickListener { openReview() }
        }
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(statusText); addView(setPointButton); addView(reviewButton)
        }
        setContentView(FrameLayout(this).apply {
            addView(surfaceView)
            addView(panel)
        })
    }

    override fun onResume() {
        super.onResume()
        if (session == null) {
            session = Session(this)
            depthActive = ArCoreGate.configureDepth(session!!)
        }
        session?.resume()
        surfaceView.onResume()
        runOnUiThread {
            if (!depthActive) statusText.text =
                "Depth API not supported on this phone: hits use planes/" +
                "feature points and are labeled LOW confidence."
        }
    }

    override fun onPause() {
        super.onPause()
        surfaceView.onPause()
        session?.pause()
    }

    override fun onDestroy() {
        super.onDestroy()
        session?.close()
        session = null
    }

    // --- GLSurfaceView.Renderer ---------------------------------------------

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        background.createOnGlThread()
    }

    override fun onSurfaceChanged(gl: GL10?, width: Int, height: Int) {
        GLES20.glViewport(0, 0, width, height)
        viewportWidth = width
        viewportHeight = height
        session?.setDisplayGeometry(
            windowManager.defaultDisplay.rotation, width, height)
    }

    override fun onDrawFrame(gl: GL10?) {
        GLES20.glClear(
            GLES20.GL_COLOR_BUFFER_BIT or GLES20.GL_DEPTH_BUFFER_BIT)
        val session = session ?: return
        session.setCameraTextureName(background.textureId)
        val frame = session.update()
        background.draw(frame)
        if (takeHit) {
            takeHit = false
            captureCenterHit(frame)
        }
    }

    /** Center-reticle hit: prefer DepthPoint (Depth API), accept Plane,
     *  then Point. World pose translation is METERS in world space. */
    private fun captureCenterHit(frame: Frame) {
        if (frame.camera.trackingState != TrackingState.TRACKING) {
            post("Not tracking yet: move the phone slowly.")
            return
        }
        val hits = frame.hitTest(
            viewportWidth / 2f, viewportHeight / 2f)
        val best = hits.firstOrNull { it.trackable is DepthPoint }
            ?: hits.firstOrNull { it.trackable is Plane }
            ?: hits.firstOrNull { it.trackable is Point }
        if (best == null) {
            post("No surface found at the reticle: try again.")
            return
        }
        val fromDepth = best.trackable is DepthPoint
        val translation = best.hitPose.translation
        val point = WorldPoint(translation[0], translation[1],
                               translation[2])
        val first = pointA
        if (first == null) {
            pointA = point
            pointAFromDepth = fromDepth
            post("Point A set (${if (fromDepth) "depth" else "surface"}). "
                 + "Aim at Point B.")
        } else {
            try {
                val draft = Normalizer.span(
                    index = drafts.size + 1, a = first, b = point,
                    depthBased = fromDepth && pointAFromDepth,
                    capturedAtMillis = System.currentTimeMillis())
                drafts.add(draft)
                post("Span ${drafts.size}: ${draft.valueFeet} ft "
                     + "(${draft.confidence}). Aim at the next Point A "
                     + "or Review.")
            } catch (exception: IllegalArgumentException) {
                post("Impossible measurement discarded: "
                     + exception.message)
            }
            pointA = null
        }
    }

    private fun post(message: String) =
        runOnUiThread { statusText.text = message }

    private fun openReview() {
        ReviewActivity.launch(
            this, jobSlug,
            intent.getStringExtra("job_name") ?: jobSlug,
            captureId, drafts,
            deviceInfo = "${Build.MANUFACTURER} ${Build.MODEL}, Android "
                + "${Build.VERSION.RELEASE}, BuilderSim Capture Android"
                + if (depthActive) ", depth" else ", no-depth")
    }
}

/** Standard camera-background renderer (external OES fullscreen quad),
 *  the hello_ar pattern reduced to its essentials. */
class BackgroundRenderer {
    var textureId = -1; private set
    private var program = 0
    private var positionAttrib = 0
    private var texCoordAttrib = 0
    private lateinit var quadCoords: FloatBuffer
    private lateinit var quadTexCoords: FloatBuffer

    fun createOnGlThread() {
        val textures = IntArray(1)
        GLES20.glGenTextures(1, textures, 0)
        textureId = textures[0]
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, textureId)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,
            GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR)
        GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,
            GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR)

        val vertex = """
            attribute vec4 a_Position;
            attribute vec2 a_TexCoord;
            varying vec2 v_TexCoord;
            void main() {
              gl_Position = a_Position;
              v_TexCoord = a_TexCoord;
            }"""
        val fragment = """
            #extension GL_OES_EGL_image_external : require
            precision mediump float;
            varying vec2 v_TexCoord;
            uniform samplerExternalOES sTexture;
            void main() {
              gl_FragColor = texture2D(sTexture, v_TexCoord);
            }"""
        program = GLES20.glCreateProgram()
        GLES20.glAttachShader(program, compile(GLES20.GL_VERTEX_SHADER, vertex))
        GLES20.glAttachShader(
            program, compile(GLES20.GL_FRAGMENT_SHADER, fragment))
        GLES20.glLinkProgram(program)
        positionAttrib = GLES20.glGetAttribLocation(program, "a_Position")
        texCoordAttrib = GLES20.glGetAttribLocation(program, "a_TexCoord")

        quadCoords = floatBufferOf(-1f, -1f, -1f, 1f, 1f, -1f, 1f, 1f)
        quadTexCoords = floatBufferOf(0f, 1f, 0f, 0f, 1f, 1f, 1f, 0f)
    }

    fun draw(frame: Frame) {
        if (frame.hasDisplayGeometryChanged()) {
            frame.transformCoordinates2d(
                Coordinates2d.OPENGL_NORMALIZED_DEVICE_COORDINATES,
                quadCoords,
                Coordinates2d.TEXTURE_NORMALIZED, quadTexCoords)
        }
        GLES20.glDisable(GLES20.GL_DEPTH_TEST)
        GLES20.glDepthMask(false)
        GLES20.glUseProgram(program)
        GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, textureId)
        GLES20.glVertexAttribPointer(
            positionAttrib, 2, GLES20.GL_FLOAT, false, 0, quadCoords)
        GLES20.glVertexAttribPointer(
            texCoordAttrib, 2, GLES20.GL_FLOAT, false, 0, quadTexCoords)
        GLES20.glEnableVertexAttribArray(positionAttrib)
        GLES20.glEnableVertexAttribArray(texCoordAttrib)
        GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
        GLES20.glDisableVertexAttribArray(positionAttrib)
        GLES20.glDisableVertexAttribArray(texCoordAttrib)
        GLES20.glDepthMask(true)
        GLES20.glEnable(GLES20.GL_DEPTH_TEST)
    }

    private fun compile(type: Int, source: String): Int {
        val shader = GLES20.glCreateShader(type)
        GLES20.glShaderSource(shader, source)
        GLES20.glCompileShader(shader)
        return shader
    }

    private fun floatBufferOf(vararg values: Float): FloatBuffer =
        ByteBuffer.allocateDirect(values.size * 4)
            .order(ByteOrder.nativeOrder()).asFloatBuffer()
            .apply { put(values); position(0) }
}
