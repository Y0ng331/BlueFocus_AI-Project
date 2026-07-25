#!/bin/bash
CURRDIR=`dirname "$0"`
BASEDIR=`cd "$CURRDIR"; pwd`

NAME="avp_agent_service"

CMD="avp_agent_service.py"
WORKDER_CMD="background_task.py"

if [ "$1" = "-d" ]; then
    shift
    EXECUTEDIR=$1
    shift
else
    EXECUTEDIR=$BASEDIR
fi

echo "RUNNING DIR : $EXECUTEDIR"
if [ ! -d "$EXECUTEDIR" ]; then
    echo "ERROR: $EXECUTEDIR is not a dir"
    exit
fi

if [[ -f venv/bin/activate ]]
then
    source venv/bin/activate
fi

if [ ! -d "$EXECUTEDIR"/conf ]; then
    echo "ERROR: could not find $EXECUTEDIR/conf/"
    exit
fi

if [ ! -d "$EXECUTEDIR"/logs ]; then
    mkdir "$EXECUTEDIR"/logs
fi

cd "$EXECUTEDIR"

PID_FILE="$EXECUTEDIR"/logs/"$NAME".pid

check_pid() {
    RETVAL=1
    if [ -f $PID_FILE ]; then
        PID=`cat $PID_FILE`
        cwd_from_pid=`lsof -p $PID 2>/dev/null | awk '/cwd/{ print $9 }'`
        echo "Pid:$PID"
        echo "WorkingDir:$cwd_from_pid"
        if [[ "$cwd_from_pid" =~ "$BASEDIR" ]]; then
            echo "service running at dir: $cwd_from_pid with pid:$PID"
            RETVAL=0
        fi
    fi
}

check_running() {
    PID=0
    RETVAL=0
    check_pid
    if [ $RETVAL -eq 0 ]; then
        echo "$CMD is running as $PID, we'll do nothing"
        exit
    fi
}


start() {
    check_running
    echo "starting $CMD ..."
    nohup python3 "$BASEDIR"/"$CMD" 2>"$EXECUTEDIR"/logs/"$NAME".err > "$EXECUTEDIR"/logs/"$NAME".out &
    PID=$!
    echo $PID > "$EXECUTEDIR"/logs/"$NAME".pid
    sleep 1
}

stop() {
    check_pid
    if [ $RETVAL -eq 0 ]; then
        echo "$CMD is running as $PID, stopping it..."
        kill -15 $(pgrep -P $PID)
        kill -15 $PID
	sleep 1
        echo "done"
    else
        echo "$CMD is not running, do nothing"
    fi

    while true; do
	    check_pid
	    if [ $RETVAL -eq 0 ]; then
		    echo "$CMD is running, waiting it's exit..."
		    sleep 1
	    else
		    echo "$CMD is stopped safely, you can restart it now"
		    break
	    fi
    done

    if [ -f $PID_FILE ]; then
        rm $PID_FILE
    fi
}

status() {
    check_pid
    if [ $RETVAL -eq 0 ]; then
        echo "$CMD is running as $PID ..."
    else
        echo "$CMD is not running"
    fi
}


RETVAL=0
case "$1" in
    start)
        start $@
	status
        ;;  
    stop)
        stop
        ;;  
    restart)
        stop
        start $@
        ;;  
    status)
        status
        ;;  
    *)  
        echo "Usage: $0 [-d EXECUTION_PATH] {start|stop|restart|status}"
        RETVAL=1
esac
#exit $RETVAL
exit 0
