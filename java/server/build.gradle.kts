plugins {
    application
}

base {
    archivesName.set("mkpkit-java-server")
}

dependencies {
    implementation(project(":core"))
    implementation("com.fasterxml.jackson.core:jackson-databind:2.23.0")

    testImplementation(platform("org.junit:junit-bom:5.12.2"))
    testImplementation("org.junit.jupiter:junit-jupiter")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}

application {
    applicationName = "mkpkit-java-server"
    mainClass = "io.github.elvuel.mkpkit.java.server.Main"
}
