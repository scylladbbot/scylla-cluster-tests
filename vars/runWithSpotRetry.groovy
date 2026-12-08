#!groovy

import org.jenkinsci.plugins.workflow.steps.FlowInterruptedException

// Run one cleanup step of an attempt (collect logs, clean resources, finish Argus), or the result email of any
// pipeline, under its own timeout.
// A failure marks the stage, and sets the build to `buildResult`. A fired timeout counts as a failure too:
// left alone, its interruption sets the build ABORTED whatever `buildResult` says, so a retry that passes
// could not make the build green again. Log collection from a reclaimed node can easily use up its timeout.
// A real abort still aborts the build, and returns true: catchError swallows the interruption so the
// remaining cleanup steps run, so the caller must not retry the attempt after it.
boolean cleanupStep(String buildResult, int minutes, Closure body) {
    def aborted = false
    catchError(buildResult: buildResult, stageResult: 'FAILURE') {
        def startedMs = currentBuild.duration
        try {
            timeout(time: minutes, unit: 'MINUTES') {
                body()
            }
        } catch (FlowInterruptedException interruption) {
            if (currentBuild.duration - startedMs < minutes * 60000) {
                aborted = true
                throw interruption
            }
            error("Timed out after ${minutes} minutes")
        }
    }
    return aborted
}
