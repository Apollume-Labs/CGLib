# Security

Please do not open a public issue for a security problem. Write to contact@apollume.com, with the steps to reproduce it.

Only the newest release gets security fixes.

CGLib reads images and camera files. Problems of interest include a file that crashes the program or makes it write outside the output folder, and any way for another website or computer to use the web app (`cglib web`). Problems inside OpenCV belong to the [OpenCV project](https://github.com/opencv/opencv/security).
